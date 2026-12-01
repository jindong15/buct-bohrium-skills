# Minimal Illustrative Example (Writing 04 — v2)

> Note: Illustrative synthetic example only (not formal test case data).

## 1. Parse, Deduplicate & Generate Compact Digest
```bash
python3 scripts/ref_manager.py \
  --mode parse-dedup \
  --input-dir /input \
  --style gbt7714 \
  --out-dir /app/work/refs
```
Supported inputs (auto-detected): `.bib`, `.ris`, `.enw` (EndNote), CNKI/RefWorks (`RT/A1/T1`), `.json`/CSL-JSON, and numbered plaintext references (`[1] ...` / `1. ...`).

## 2. Synchronize & Renumber Mixed Inline Citations (`[@key]`, `\cite{}`, `[N]`, `(Author, Year)`)
```bash
python3 scripts/ref_manager.py \
  --mode sync-and-verify \
  --library /app/work/refs/library_canonical.json \
  --manuscript /app/work/refs/draft_synced.md \
  --style gbt7714 \
  --out-manuscript /app/output/manuscript_synced.md \
  --out-bib /app/output/references_formatted.txt \
  --result /app/output/result.json \
  --case /input/case.json
```

## 3. Illustrative Output (`references_formatted.txt` — GB/T 7714-2015)
```text
[1] Chen, L., Wu, H. Self-Assembled Fluorescent Nanoprobes[J]. Angew. Chem. Int. Ed., 2021, 60(12): 6500-6510. DOI: 10.1002/anie.202015000.
[2] Ji, Chendong, Yin, Meizhen. From Dyestuff Chemistry to Cancer Theranostics[J]. Acc. Chem. Res., 2019, 52: 2266-2277. DOI: 10.1021/acs.accounts.9b00221.
[3] 张伟, 李娜, 王强, 等. 近红外二区有机荧光探针在肿瘤成像中的研究进展[J]. 化学进展, 2022, 34(5): 1012-1025. DOI: 10.7536/PC210901.
```
