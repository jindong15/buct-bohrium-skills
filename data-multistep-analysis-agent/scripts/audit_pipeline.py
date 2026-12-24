#!/usr/bin/env python3
"""
audit_pipeline.py (v3) — End-to-end cross-stage integrity, list-path backfill
manifest reconciliation (handles dotted column names like `sepal.length`),
figure-to-stats fidelity, chart rationale completeness, finite-JSON hygiene,
and Harbor contract auditor for data-multistep-analysis-agent (agent-6aefb2fd).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_json_path(obj: Any, path_spec: Union[str, List[Any]]) -> Any:
    """Resolve either a list path (preferred; safe for dotted column names & lists)
    or a legacy dot-separated string path (with greedy dotted-key fallback)."""
    if isinstance(path_spec, list):
        cur = obj
        for part in path_spec:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and isinstance(part, int) and 0 <= part < len(cur):
                cur = cur[part]
            else:
                return None
        return cur

    # Legacy string path with recursive greedy match for keys containing '.'
    parts = str(path_spec).split(".")

    def _rec(node: Any, idx: int) -> Any:
        if idx >= len(parts):
            return node
        if isinstance(node, dict):
            for end in range(len(parts), idx, -1):
                cand = ".".join(parts[idx:end])
                if cand in node:
                    res = _rec(node[cand], end)
                    if res is not None:
                        return res
        elif isinstance(node, list):
            try:
                li = int(parts[idx])
                if 0 <= li < len(node):
                    return _rec(node[li], idx + 1)
            except ValueError:
                return None
        return None

    return _rec(obj, 0)


def _has_nonfinite_json_token(raw_text: str) -> bool:
    return bool(re.search(r'(?<!")\b(?:NaN|Infinity|-Infinity)\b(?!")', raw_text))


def audit_pipeline(work_dir: Path, out_dir: Path, case_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    req_stages = [
        "stage1_ingest.json",
        "stage2_clean.json",
        "stage3_stats.json",
        "stage4_viz.json",
        "stage5_report_audit.json",
    ]
    loaded_stages: Dict[str, Dict[str, Any]] = {}
    for sf in req_stages:
        sp = work_dir / sf
        if not sp.is_file():
            errors.append(f"Missing stage checkpoint: {sf}")
        else:
            obj = json.loads(sp.read_text(encoding="utf-8"))
            loaded_stages[sf] = obj
            if obj.get("status") == "failed":
                errors.append(f"Stage checkpoint {sf} has status='failed' (error_type={obj.get('error_type')}: {obj.get('error')})")

    if errors:
        return {"passed": False, "error_count": len(errors), "warning_count": len(warnings), "errors": errors, "warnings": warnings}

    s1 = loaded_stages["stage1_ingest.json"]
    s2 = loaded_stages["stage2_clean.json"]
    s3 = loaded_stages["stage3_stats.json"]
    s4 = loaded_stages["stage4_viz.json"]
    s5 = loaded_stages["stage5_report_audit.json"]

    # 1. Verify raw inputs untouched
    in_dir = Path(s1["input_dir"])
    for rel, orig_hash in (s1.get("raw_checksums") or {}).items():
        fp = in_dir / rel
        if not fp.is_file() or _sha256(fp) != orig_hash:
            errors.append(f"Raw input integrity violation: {rel}")

    # 2. Verify required output artifacts exist & cleaned row count matches stage2
    req_outputs = [
        "cleaned_dataset.csv",
        "cleaning_rules.json",
        "figure_captions.md",
        "analysis_report.md",
        "backfill_manifest.json",
        "reproduce.sh",
        "result.json",
    ]
    if (s1.get("chosen_source") or {}).get("kind") == "sqlite" or (s1.get("sql_queries") or []):
        req_outputs.append("sql_audit_log.sql")
    for fname in req_outputs:
        fp = out_dir / fname
        if not fp.is_file() or fp.stat().st_size == 0:
            errors.append(f"Missing or empty output artifact: {fname}")

    cleaned_p = out_dir / "cleaned_dataset.csv"
    if cleaned_p.is_file():
        with cleaned_p.open("r", encoding="utf-8", newline="") as f:
            actual_cleaned_rows = sum(1 for _ in csv.DictReader(f))
        if actual_cleaned_rows != int(s2.get("rows_cleaned", -1)):
            errors.append(f"cleaned_dataset.csv row count {actual_cleaned_rows} != stage2 rows_cleaned {s2.get('rows_cleaned')}.")

    # 3. Validate SVG XML & chart rationale across generated figures
    figs = s4.get("figures") or []
    for fg in figs:
        sp = Path(fg["svg_path"])
        if not sp.is_file():
            errors.append(f"Missing SVG figure: {sp.name}")
            continue
        try:
            root = ET.fromstring(sp.read_text(encoding="utf-8"))
            tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
            if "image" in tags or "text" not in tags:
                errors.append(f"{sp.name} must contain editable <text> and zero embedded raster <image>.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {sp.name}: {exc}")
        if not (fg.get("chart_rationale") or "").strip():
            errors.append(f"Figure {fg.get('svg_file')} missing non-empty chart_rationale.")
        if not (fg.get("rejected_alternatives") or "").strip():
            errors.append(f"Figure {fg.get('svg_file')} missing non-empty rejected_alternatives.")

    # 4. Cross-check figure group means in stage4 against stage3 within 1e-4
    q_by_id = {q["id"]: q for q in (s3.get("question_results") or []) if q.get("status") == "ok"}
    prim_gc = (s3.get("primary") or {}).get("group_comparison") or {}
    for fg in figs:
        if fg.get("chart_type") == "group_compare" and isinstance(fg.get("plotted_aggregates"), dict):
            qid = fg.get("question_id")
            src_gm = (
                (q_by_id[qid].get("key_metrics") or {}).get("group_means")
                if qid in q_by_id
                else prim_gc.get("group_means")
            ) or {}
            for gname, pvals in fg["plotted_aggregates"].items():
                if gname in src_gm:
                    diff = abs(float(pvals["mean"]) - float(src_gm[gname]["mean"]))
                    if diff > 1e-4:
                        errors.append(f"Figure {fg['svg_file']} group '{gname}' mean mismatch: {pvals['mean']} vs stage3 {src_gm[gname]['mean']}.")

    # 5. Cross-check report backfilled numbers & backfill_manifest.json within 1e-4
    rep_md = (out_dir / "analysis_report.md").read_text(encoding="utf-8") if (out_dir / "analysis_report.md").is_file() else ""
    t_col = s3.get("target_col")
    t_desc = ((s3.get("primary") or {}).get("descriptives") or {}).get(t_col, {}) if t_col else {}

    def _check_num_in_report(label: str, expected: Optional[float]) -> None:
        if expected is None:
            return
        m = re.search(rf"`{re.escape(label)}`:\s*([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)", rep_md, re.IGNORECASE)
        if not m:
            errors.append(f"analysis_report.md missing backfilled metric `{label}`.")
            return
        got = float(m.group(1))
        if abs(got - float(expected)) > 1e-4:
            errors.append(f"Number drift for `{label}`: report={got} vs stage3/stage2={expected} (> 1e-4).")

    _check_num_in_report("rows_raw", float(s2["rows_raw"]))
    _check_num_in_report("rows_cleaned", float(s2["rows_cleaned"]))
    _check_num_in_report("target_mean", t_desc.get("mean"))
    _check_num_in_report("target_sd", t_desc.get("sd"))

    bm_path = out_dir / "backfill_manifest.json"
    if bm_path.is_file():
        manifest = json.loads(bm_path.read_text(encoding="utf-8"))
        for entry in manifest:
            sf = entry.get("stage_file", "")
            jpath = entry.get("json_path")
            val = entry.get("value")
            rendered = str(entry.get("rendered", ""))
            st_obj = loaded_stages.get(sf)
            if st_obj is None:
                errors.append(f"backfill_manifest references unknown stage_file: {sf}")
                continue
            resolved = _resolve_json_path(st_obj, jpath) if jpath is not None else None
            if resolved is None:
                errors.append(f"backfill_manifest json_path '{jpath}' not found in {sf}.")
            elif isinstance(val, (int, float)) and isinstance(resolved, (int, float)):
                if abs(float(val) - float(resolved)) > 1e-4:
                    errors.append(f"backfill_manifest drift for {entry.get('label')}: {val} != {resolved}.")
            if rendered and rendered not in rep_md:
                errors.append(f"backfill_manifest rendered token '{rendered}' missing from analysis_report.md.")

    # 6. Check every executed group_compare question includes effect_size & ci95
    for q in (s3.get("question_results") or []):
        if q.get("status") == "ok" and q.get("type") == "group_compare":
            if not q.get("effect_size") or not q.get("ci95"):
                errors.append(f"Question {q.get('id')} (group_compare) missing required effect_size or ci95.")

    # 7. Verify result.json finite JSON tokens & Harbor contract
    res_p = out_dir / "result.json"
    if res_p.is_file():
        raw_res = res_p.read_text(encoding="utf-8")
        if _has_nonfinite_json_token(raw_res):
            errors.append("result.json contains illegal literal NaN/Infinity JSON token.")
        res = json.loads(raw_res)
        exp_cid = str(s1.get("case_id") or "")
        if case_path and case_path.is_file():
            cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
        if exp_cid and str(res.get("case_id") or "") != exp_cid:
            errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
        for req in ("status", "sources", "uncertainty"):
            if req not in res:
                errors.append(f"result.json missing required Harbor field '{req}'.")
        for ck in s1.get("output_contract_keys") or []:
            if ck not in res:
                errors.append(f"result.json missing output_contract field '{ck}'.")
        low_cf = res.get("low_confidence_fields") or []
        if low_cf:
            warnings.append(f"output_contract fields mapped with low-confidence fallback; review manually: {low_cf}")

    return {
        "passed": len(errors) == 0,
        "checkpoints_verified": len(loaded_stages),
        "figures_verified": len(figs),
        "backfilled_metrics": s5.get("backfilled_metrics"),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit 5-stage pipeline checkpoints, manifest, figures, rationale & Harbor contract.")
    parser.add_argument("--work-dir", default="/app/work/pipeline")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = audit_pipeline(Path(args.work_dir), Path(args.out_dir), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
