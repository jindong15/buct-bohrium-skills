#!/usr/bin/env python3
"""
validate_stats_result.py — Independent methodological rigor & Harbor contract auditor
for data-stats-inference-audit (challenge-c0e1e220).

Blocks bare p-value reporting by checking:
1. Assumption diagnostics (normality + variance homogeneity) present for group comparisons.
2. Effect sizes & 95% CIs present on every inferential result.
3. Multiple-comparison adjustment (Holm / BH-FDR) present for >=3-group designs.
4. Exact-duplicate sensitivity analysis present whenever exact_duplicate_rows > 0.
5. Practical vs statistical significance explicitly discussed in statistical_report.md.
6. Harbor case_id, status, sources, uncertainty & output_contract fields satisfied.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def validate_stats(
    profile_path: Path,
    stats_json_path: Path,
    report_md_path: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    stats = json.loads(stats_json_path.read_text(encoding="utf-8"))
    res = json.loads(result_path.read_text(encoding="utf-8"))
    report = report_md_path.read_text(encoding="utf-8")

    prim = stats.get("primary_analysis") or {}
    if not prim.get("descriptives"):
        errors.append("Missing descriptive statistics in primary_analysis.")
    else:
        for col, d in prim["descriptives"].items():
            if d.get("n", 0) >= 2 and "ci95_mean" not in d:
                errors.append(f"Descriptive stats for '{col}' missing 95% CI ('ci95_mean').")

    gc = prim.get("group_comparison") or {}
    if gc:
        if not gc.get("assumption_checks"):
            errors.append("Group comparison missing assumption_checks (normality / variance homogeneity).")
        if not gc.get("effect_size_summary"):
            errors.append("Group comparison missing effect_size_summary (bare p-values forbidden).")
        if gc.get("design") == "multi_group_independent":
            ph = gc.get("post_hoc_pairwise") or []
            if not ph:
                errors.append("Multi-group comparison (>=3 groups) missing post_hoc_pairwise comparisons.")
            else:
                for p in ph:
                    if "welch_p_holm" not in p or "mwu_p_bh_fdr" not in p:
                        errors.append(f"Post-hoc pair {p.get('pair')} missing Holm/BH-FDR multiplicity adjustment.")
                        break
                    if "ci95_diff_analytic" not in p:
                        errors.append(f"Post-hoc pair {p.get('pair')} missing 95% CI.")
                        break

    if int(stats.get("exact_duplicate_rows", 0)) > 0 and not stats.get("deduplicated_sensitivity_analysis"):
        errors.append("Dataset contains exact duplicates but deduplicated_sensitivity_analysis is missing.")

    if not re.search(r"practical\s+significance|实际意义", report, re.IGNORECASE):
        errors.append("statistical_report.md does not explicitly distinguish statistical vs practical significance.")

    exp_cid = str(profile.get("case_id") or "")
    if case_path and case_path.is_file():
        cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
    if exp_cid and str(res.get("case_id") or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in profile.get("output_contract_keys") or []:
        if ck not in res:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate statistical rigor, effect sizes, CIs & Harbor contract.")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stats-json", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = validate_stats(
        Path(args.profile),
        Path(args.stats_json),
        Path(args.report),
        Path(args.result),
        Path(args.case) if args.case else None,
    )
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
