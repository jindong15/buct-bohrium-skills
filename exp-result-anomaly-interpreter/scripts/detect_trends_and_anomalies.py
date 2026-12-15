#!/usr/bin/env python3
"""
detect_trends_and_anomalies.py — Deterministic statistical trend, grouped-factor
comparison, & anomaly detector + 5-part evidence-bound result validator for
exp-result-anomaly-interpreter (challenge-8354c69a, v2).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _median(vals: List[float]) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    return (s[mid - 1] + s[mid]) / 2.0 if n % 2 == 0 else s[mid]


def _quantile(sorted_vals: List[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def _robust_outliers(items: List[Tuple[str, float]], metric_name: str, source_loc: str) -> Dict[str, Any]:
    vals = [v for _, v in items]
    if len(vals) < 4:
        return {"metric": metric_name, "source": source_loc, "n": len(vals), "anomalies": []}
    sv = sorted(vals)
    q1, med, q3 = _quantile(sv, 0.25), _median(sv), _quantile(sv, 0.75)
    iqr = q3 - q1
    mad = _median([abs(v - med) for v in vals])
    mean = sum(vals) / len(vals)
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / max(1, len(vals) - 1))

    lo_15, hi_15 = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    anomalies: List[Dict[str, Any]] = []
    for rec_id, val in items:
        mad_z = (0.6745 * abs(val - med) / mad) if mad > 1e-12 else (abs(val - med) / max(sd, 1e-12) if sd > 1e-12 else 0.0)
        flag_iqr = (iqr > 1e-12) and (val < lo_15 or val > hi_15)
        flag_mad = mad_z >= 3.5
        if flag_iqr or flag_mad:
            anomalies.append(
                {
                    "id": rec_id,
                    "source": source_loc,
                    "metric": metric_name,
                    "value": round(val, 6),
                    "median": round(med, 6),
                    "iqr_bounds": [round(lo_15, 6), round(hi_15, 6)],
                    "mad_z": round(mad_z, 3),
                    "rule": "iqr_1.5+mad_z" if (flag_iqr and flag_mad) else ("mad_z>=3.5" if flag_mad else "iqr_1.5"),
                }
            )
    return {
        "metric": metric_name,
        "source": source_loc,
        "n": len(vals),
        "mean": round(mean, 6),
        "sd": round(sd, 6),
        "cv_pct": round(100.0 * sd / abs(mean), 3) if abs(mean) > 1e-12 else None,
        "median": round(med, 6),
        "iqr": round(iqr, 6),
        "anomalies": anomalies,
    }


def _grouped_summaries(rows: List[List[str]], src_label: str) -> List[Dict[str, Any]]:
    """Compute per-group mean/SD/median/CV across low-cardinality categorical columns (e.g., estimator, split, treatment)."""
    if len(rows) < 4:
        return []
    headers = rows[0]
    data = rows[1:]
    cat_cols: List[int] = []
    num_cols: List[int] = []
    for ci, _ in enumerate(headers):
        num_cnt = 0
        non_empty: List[str] = []
        for r in data:
            if ci < len(r) and r[ci].strip():
                non_empty.append(r[ci].strip())
                try:
                    fv = float(r[ci].strip())
                    if math.isfinite(fv):
                        num_cnt += 1
                except ValueError:
                    pass
        if not non_empty:
            continue
        if num_cnt >= len(non_empty) * 0.8:
            num_cols.append(ci)
        elif 2 <= len(set(non_empty)) <= min(12, max(2, len(non_empty) // 2)):
            cat_cols.append(ci)

    out: List[Dict[str, Any]] = []
    for gc in cat_cols[:2]:
        gname = str(headers[gc] or f"col_{gc}")
        for nc in num_cols[:6]:
            mname = str(headers[nc] or f"col_{nc}")
            groups: Dict[str, List[float]] = {}
            for r in data:
                if gc < len(r) and nc < len(r):
                    k = r[gc].strip()
                    try:
                        fv = float(r[nc].strip())
                        if k and math.isfinite(fv):
                            groups.setdefault(k, []).append(fv)
                    except ValueError:
                        pass
            if len(groups) >= 2:
                gstats = {}
                for k, vs in sorted(groups.items()):
                    mn = sum(vs) / len(vs)
                    sd = math.sqrt(sum((v - mn) ** 2 for v in vs) / max(1, len(vs) - 1)) if len(vs) > 1 else 0.0
                    gstats[k] = {
                        "n": len(vs),
                        "mean": round(mn, 6),
                        "sd": round(sd, 6),
                        "median": round(_median(vs), 6),
                        "min": round(min(vs), 6),
                        "max": round(max(vs), 6),
                    }
                out.append({"source": src_label, "group_by": gname, "metric": mname, "groups": gstats})
    return out


def analyze_inventory(inv: Dict[str, Any]) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    grouped_trends: List[Dict[str, Any]] = []

    traces = inv.get("raw_traces") or []
    if len(traces) >= 4:
        col_keys = list((traces[0].get("numeric_summary") or {}).keys())
        for ck in col_keys:
            peak_items: List[Tuple[str, float]] = []
            min_items: List[Tuple[str, float]] = []
            for t in traces:
                ns = (t.get("numeric_summary") or {}).get(ck)
                if ns and ns.get("max") is not None:
                    peak_items.append((t["file"], float(ns["max"])))
                if ns and ns.get("min") is not None:
                    min_items.append((t["file"], float(ns["min"])))
            if peak_items:
                findings.append(_robust_outliers(peak_items, f"{ck}.max", "raw_traces_population"))
            if min_items:
                findings.append(_robust_outliers(min_items, f"{ck}.min", "raw_traces_population"))
        for t in traces:
            if t.get("missing_cells", 0) > 0:
                findings.append(
                    {
                        "metric": "missing_cells",
                        "source": t["file"],
                        "anomalies": [{"id": t["file"], "source": t["file"], "metric": "missing_cells", "value": t["missing_cells"], "rule": "missing>0"}],
                    }
                )
            for ck, ns in (t.get("numeric_summary") or {}).items():
                if ns.get("count", 0) >= 8 and ns.get("near_constant_steps", 0) >= max(4, ns["count"] * 0.3):
                    findings.append(
                        {
                            "metric": f"{ck}.flatline",
                            "source": t["file"],
                            "anomalies": [{"id": t["file"], "source": t["file"], "metric": "near_constant_steps", "value": ns["near_constant_steps"], "rule": "flatline/saturation>=30%"}],
                        }
                    )

    def _scan_rows(rows: List[List[str]], src_label: str) -> None:
        grouped_trends.extend(_grouped_summaries(rows, src_label))
        if len(rows) < 5:
            return
        headers = rows[0]
        for col_i, h in enumerate(headers):
            items: List[Tuple[str, float]] = []
            for r_idx, row in enumerate(rows[1:], 2):
                if col_i >= len(row):
                    continue
                try:
                    fv = float(row[col_i])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(fv):
                    rec_id = f"row_{r_idx}:{row[0]}" if row and row[0] else f"row_{r_idx}"
                    items.append((rec_id, fv))
            if len(items) >= 4:
                findings.append(_robust_outliers(items, str(h or f"col_{col_i}"), src_label))

    for wb in inv.get("workbooks") or []:
        for sname, rows in (wb.get("sheets") or {}).items():
            _scan_rows(rows, f"{wb['file']}::{sname}")
    for tb in inv.get("tables") or []:
        if tb.get("sample_rows"):
            _scan_rows(tb["sample_rows"], tb["file"])

    all_anomalies = []
    for f in findings:
        all_anomalies.extend(f.get("anomalies") or [])
    return {
        "case_id": inv.get("case_id") or "",
        "metric_summaries": [{k: v for k, v in f.items() if k != "anomalies"} for f in findings],
        "grouped_trends": grouped_trends,
        "detected_anomalies": all_anomalies,
        "anomaly_count": len(all_anomalies),
    }


def validate_result(inv: Dict[str, Any], result_obj: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    exp_cid = str(inv.get("case_id") or "").strip()
    if exp_cid and str(result_obj.get("case_id") or "").strip() != exp_cid:
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result_obj.get('case_id')!r}")

    for base_f in ("case_id", "result", "status"):
        if base_f not in result_obj:
            errors.append(f"result.json missing unified field: {base_f}")

    inner = result_obj.get("result") if isinstance(result_obj.get("result"), dict) else {}
    for ck in inv.get("contract_keys") or []:
        if ck not in result_obj and ck not in inner:
            errors.append(f"Missing output_contract field: {ck}")

    req_sections = ("result_trends", "anomalies", "ranked_possible_causes", "verification_steps", "follow_up_experiments")
    for sec in req_sections:
        val = inner.get(sec) if sec in inner else result_obj.get(sec)
        if not val:
            errors.append(f"Missing mandatory 5-part interpretation section: {sec}")

    anoms = inner.get("anomalies") or result_obj.get("anomalies") or []
    if isinstance(anoms, list):
        for idx, a in enumerate(anoms, 1):
            if isinstance(a, dict) and not (a.get("source") or a.get("file") or a.get("location")):
                errors.append(f"Anomaly #{idx} lacks source/file/row provenance citation.")

    causes = inner.get("ranked_possible_causes") or result_obj.get("ranked_possible_causes") or []
    if isinstance(causes, list):
        for idx, c in enumerate(causes, 1):
            if isinstance(c, dict):
                if not c.get("supporting_evidence"):
                    errors.append(f"Cause #{idx} missing supporting_evidence.")
                if "excluding_evidence" not in c and "conflicting_evidence" not in c:
                    warnings.append(f"Cause #{idx} should list excluding_evidence / alternative hypotheses.")

    unc = result_obj.get("uncertainty") or result_obj.get("uncertainties") or inner.get("uncertainty")
    if not unc:
        warnings.append("Missing explicit uncertainty / retained source ambiguity list.")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect trends/anomalies & validate 5-part interpretation report.")
    parser.add_argument("--inventory", default="/app/work/exp/data_inventory.json")
    parser.add_argument("--result", default=None)
    parser.add_argument("--validate-result", action="store_true")
    parser.add_argument("--out", default="/app/work/exp/quantitative_findings.json")
    args = parser.parse_args()

    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8", errors="replace"))
    if args.validate_result:
        res_obj = json.loads(Path(args.result).read_text(encoding="utf-8", errors="replace")) if (args.result and Path(args.result).is_file()) else {}
        out_data = validate_result(inv, res_obj)
    else:
        out_data = analyze_inventory(inv)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out_data, ensure_ascii=False, indent=2))
    return 0 if out_data.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
