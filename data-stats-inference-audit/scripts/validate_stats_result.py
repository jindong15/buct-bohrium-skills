#!/usr/bin/env python3
"""
validate_stats_result.py — v3 independent methodological rigor, residual diagnostics,
raw SHA-256 integrity, finite-JSON, report reconciliation & Harbor contract auditor
for data-stats-inference-audit (challenge-c0e1e220).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_ci95(ci: Any, label: str, errors: List[str]) -> None:
    if not isinstance(ci, list) or len(ci) != 2:
        errors.append(f"Invalid 95% CI format for {label}: {ci!r}")
        return
    try:
        lo, hi = float(ci[0]), float(ci[1])
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo > hi + 1e-9:
            errors.append(f"Invalid 95% CI bounds for {label}: [{lo}, {hi}]")
    except Exception:
        errors.append(f"Non-numeric 95% CI for {label}: {ci!r}")


def _has_nonfinite_json_token(raw_text: str) -> bool:
    return bool(re.search(r'(?<!")\b(?:NaN|Infinity|-Infinity)\b(?!")', raw_text))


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
    raw_stats_txt = stats_json_path.read_text(encoding="utf-8")
    raw_res_txt = result_path.read_text(encoding="utf-8")
    if _has_nonfinite_json_token(raw_stats_txt):
        errors.append("statistical_results.json contains non-standard NaN/Infinity tokens.")
    if _has_nonfinite_json_token(raw_res_txt):
        errors.append("result.json contains non-standard NaN/Infinity tokens.")
    stats = json.loads(raw_stats_txt)
    res = json.loads(raw_res_txt)
    report = report_md_path.read_text(encoding="utf-8")

    # 1. Raw input SHA-256 immutability
    in_dir = Path(profile.get("input_dir", ""))
    for rel, orig_hash in (profile.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file() or _sha256(fp) != orig_hash:
            errors.append(f"Raw input integrity violation: {rel}")

    # 2. Required companion artifacts
    out_dir = stats_json_path.parent
    repro_p = out_dir / "reproduce.sh"
    if not repro_p.is_file() or repro_p.stat().st_size == 0:
        errors.append("Missing or empty required artifact: reproduce.sh")
    if stats.get("sql_audit_log_path"):
        sp = out_dir / str(stats["sql_audit_log_path"])
        if not sp.is_file() or sp.stat().st_size == 0:
            errors.append(f"Missing or empty SQL audit log: {stats['sql_audit_log_path']}")

    is_partial = stats.get("status") == "partial"
    prim = stats.get("primary_analysis") or {}

    if not is_partial:
        if not prim.get("descriptives"):
            errors.append("Missing descriptive statistics in primary_analysis.")
        else:
            for col, d in prim["descriptives"].items():
                if d.get("n", 0) >= 2:
                    if "ci95_mean" not in d:
                        errors.append(f"Descriptive stats for '{col}' missing CI ('ci95_mean').")
                    else:
                        _check_ci95(d["ci95_mean"], f"descriptives.{col}.ci95_mean", errors)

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
                            errors.append(f"Post-hoc pair {p.get('pair')} missing CI.")
                            break
                        _check_ci95(p["ci95_diff_analytic"], f"post_hoc.{p.get('pair')}", errors)

        corrs = prim.get("correlations") or []
        valid_corrs = [c for c in corrs if c.get("pearson_p") is not None]
        if len(valid_corrs) >= 2:
            for c in valid_corrs:
                if "pearson_p_bh_fdr" not in c or "spearman_p_bh_fdr" not in c:
                    errors.append(f"Correlation '{c.get('x_col')}' vs '{c.get('y_col')}' missing BH-FDR multiplicity adjustment.")
                    break

        ols = prim.get("multivariable_ols")
        if not gc and len(valid_corrs) >= 2:
            if not ols or ols.get("r2") is None or ols.get("adj_r2") is None:
                errors.append("Continuous multivariable dataset (>=2 predictors, no group comparison) missing multivariable_ols (r2/adj_r2).")
        if ols and ols.get("coefficients"):
            rd = ols.get("residual_diagnostics") or {}
            if not rd.get("normality") or not rd.get("breusch_pagan"):
                errors.append("multivariable_ols missing residual_diagnostics (normality / breusch_pagan).")
            for cf in ols["coefficients"]:
                if "ci95" not in cf or "vif" not in cf or "se_hc3" not in cf:
                    errors.append(f"OLS coefficient '{cf.get('predictor')}' missing ci95, vif, or se_hc3.")
                    break
                _check_ci95(cf["ci95"], f"ols.{cf.get('predictor')}.ci95", errors)

        # Numeric report reconciliation within 1e-4
        def _chk_num(label: str, expected: Any) -> None:
            if expected is None:
                return
            m = re.search(rf"`{re.escape(label)}`:\s*([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)", report, re.I)
            if not m:
                errors.append(f"statistical_report.md missing reconciled metric `{label}`.")
                return
            got = float(m.group(1))
            if abs(got - float(expected)) > 1e-4:
                errors.append(f"Numeric drift for `{label}`: report={got} vs json={expected} (> 1e-4).")

        _chk_num("rows_total", prim.get("row_count"))
        t_col = stats.get("target_col")
        if t_col and t_col in (prim.get("descriptives") or {}):
            td = prim["descriptives"][t_col]
            _chk_num("target_mean", td.get("mean"))
            _chk_num("target_sd", td.get("sd"))

    if not stats.get("chart_recommendations"):
        errors.append("Missing chart_recommendations in statistical_results.json.")

    if int(stats.get("exact_duplicate_rows", 0)) > 0:
        if not stats.get("deduplicated_sensitivity_analysis"):
            errors.append("Dataset contains exact duplicates but deduplicated_sensitivity_analysis is missing.")
        if not re.search(r"Deduplicated", report, re.IGNORECASE):
            errors.append("Dataset contains exact duplicates but statistical_report.md lacks Deduplicated sensitivity table row.")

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

    low_cf = res.get("low_confidence_fields") or []
    if low_cf:
        warnings.append(f"output_contract fields mapped with low-confidence fallback: {low_cf}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate statistical rigor, residual diagnostics, integrity & Harbor contract (v3).")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stats-json", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = validate_stats(
        Path(args.profile), Path(args.stats_json), Path(args.report),
        Path(args.result), Path(args.case) if args.case else None,
    )
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
