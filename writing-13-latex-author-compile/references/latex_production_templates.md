# LaTeX Production Templates & Root-Cause Repair Playbook

## 1. Clean Journal/Conference Preamble (English `pdflatex` / `xelatex`)
```latex
\documentclass[11pt,a4paper]{article}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb,mathtools}
\usepackage{siunitx}
\usepackage{graphicx}
\usepackage{booktabs,tabularx,multirow,longtable}
\usepackage[numbers,sort&compress]{natbib}
\usepackage[hidelinks]{hyperref} % Load LAST (before cleveref if used)
```
For Chinese or bilingual manuscripts, compile with **`xelatex`** and use `\documentclass[UTF8]{ctexart}` (verify installed CJK fonts via `fc-list :lang=zh`).

## 2. Wide & Multi-Page Tables Without `\resizebox` Distortion
```latex
\begin{table}[t]
  \centering
  \caption{Summary of performance metrics across experimental conditions.}
  \label{tab:results}
  \begin{tabularx}{\linewidth}{@{}l X S[table-format=2.1] S[table-format=1.2]@{}}
    \toprule
    Model & Key Condition & {PCE (\%)} & {MAE} \\
    \midrule
    Baseline & 298 K, dry gas & 31.4 & 0.24 \\
    Proposed & 298 K, dry gas & 52.3 & 0.12 \\
    \bottomrule
  \end{tabularx}
\end{table}
```
For tables spanning multiple pages, use `\begin{longtable}` with `\endfirsthead` and `\endhead` so headers repeat automatically on every page.

## 3. Math & Units Typography Hygiene
- Use `\begin{align}` with `\label{eq:...}` and `\eqref{eq:...}`; suppress intermediate numbers with `\nonumber`.
- Keep physical units upright (`\SI{808}{nm}` or `\mathrm{mol\,kg^{-1}}`), variables italic (`$T$`, `$P$`), and chemical formulas upright (`\mathrm{CO_2}`).
- Never leave unescaped `_`, `%`, `&`, `#` in body prose or URLs (`\url{...}`).
