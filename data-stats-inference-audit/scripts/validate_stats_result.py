#!/usr/bin/env python3
"""
validate_stats_result.py (v4) — Non-destructive statistical output verifier.

Hard errors ONLY on true defects:
  1. Raw input SHA-256 mutation.
  2. Non-finite JSON (NaN/Infinity) or invalid JSON in statistical_results.json / result.json.
  3. case_id mismatch or missing output_contract mandatory fields/files.
  4. Numeric drift (> tol) in backfill_manifest.json vs JSON/report.
Prose/section checks in statistical_report.md are non-blocking WARNINGS so agents
can write tailored, crisp reports directly answering task.md without false rejections.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_list_path(obj: Any, tokens: Sequence[Any]) -> Tuple[bool, Any]:
    cur = obj
    for tok in tokens:
        if isinstance(cur, dict) and str(tok) in cur:
            cur = cur[str(tok)]
        elif isinstance(cur, list) and isinstance(tok, int) and 0 <= tok < len(cur):
            cur = cur[tok]
        else:
            return False, None
    return True, cur


def _extract_nums(txt: str) -> List[float]:
    out = []
    for m in re.finditer(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", txt):
        try:
            v = float(m.group(0))
            if math.isfinite(v):
                out.append(v)
        except ValueError:
            continue
    return out


def validate(profile_path: Path, output_dir: Path, report_name: str = "statistical_report.md") -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    prof = json.loads(profile_path.read_text(encoding="utf-8", errors="replace"))

    # 1. Raw input immutability
    for fm in prof.get("files") or []:
        p = Path(fm["path"])
        if not p.is_file():
            errors.append(f"Raw input missing: {fm['rel_path']}")
        elif _sha256(p) != fm.get("sha256"):
            errors.append(f"Raw input mutated (SHA-256 mismatch): {fm['rel_path']}")

    # 2. Strict finite JSON check for statistical_results.json (if present) & result.json
    def _load_strict(p: Path, label: str) -> Optional[Dict[str, Any]]:
        try:
            obj = json.loads(p.read_text(encoding="utf-8", errors="replace"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-finite token: {c}")))
            if not isinstance(obj, dict):
                errors.append(f"{label} root must be a JSON object.")
                return None
            return obj
        except Exception as exc:
            errors.append(f"Invalid/non-finite {label}: {exc}")
            return None

    sr_p = output_dir / "statistical_results.json"
    if sr_p.is_file():
        _load_strict(sr_p, "statistical_results.json")
    else:
        warnings.append("Recommended statistical_results.json not found.")

    res_p = output_dir / "result.json"
    res_obj = _load_strict(res_p, "result.json") if res_p.is_file() else None
    if res_obj is None and not res_p.is_file():
        errors.append("Missing required /app/output/result.json.")

    if res_obj is not None:
        exp_cid = str(prof.get("case_id") or "").strip()
        if exp_cid and str(res_obj.get("case_id") or "").strip() != exp_cid:
            errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res_obj.get('case_id')!r}")
        for req in ("case_id", "status"):
            if req not in res_obj:
                errors.append(f"result.json missing required field: {req}")
        contract = prof.get("output_contract") or {}
        inner = res_obj.get("result") if isinstance(res_obj.get("result"), dict) else {}
        req_fields = contract.get("required_fields") or contract.get("mandatory_fields") or []
        if isinstance(req_fields, list):
            for f in req_fields:
                fn = f.get("name") if isinstance(f, dict) else str(f)
                if fn not in res_obj and fn not in inner:
                    errors.append(f"Missing output_contract mandatory field: {fn}")

    # 3. Non-blocking prose warnings on report
    rep_p = output_dir / report_name
    rep_txt = ""
    if not rep_p.is_file() or rep_p.stat().st_size == 0:
        warnings.append(f"Recommended report missing or empty: {report_name}")
    else:
        rep_txt = rep_p.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"practical|实际意义|effect size|效应量", rep_txt, re.I):
            warnings.append("Consider distinguishing statistical vs. practical significance / effect sizes in statistical_report.md.")

    if prof.get("has_sqlite") and not (output_dir / "sql_audit_log.sql").is_file():
        warnings.append("SQLite input present, but sql_audit_log.sql is missing.")

    # 4. Backfill numeric reconciliation
    bf_p = output_dir / "backfill_manifest.json"
    checked = 0
    if bf_p.is_file() and rep_txt:
        try:
            man = json.loads(bf_p.read_text(encoding="utf-8", errors="replace"))
            rnums = _extract_nums(rep_txt)
            cache: Dict[str, Any] = {}
            for ent in man.get("entries") or []:
                lbl, exp, tol = str(ent.get("label") or ""), float(ent["value"]), float(ent.get("tol", 1e-4))
                sf, jp = str(ent.get("source_file") or ""), ent.get("json_path")
                if sf and isinstance(jp, list):
                    if sf not in cache:
                        sp = output_dir / sf
                        cache[sf] = json.loads(sp.read_text(encoding="utf-8", errors="replace")) if sp.is_file() else None
                    if cache[sf] is not None:
                        ok, gv = _resolve_list_path(cache[sf], jp)
                        if ok and isinstance(gv, (int, float)) and abs(float(gv) - exp) > tol:
                            errors.append(f"JSON drift for {lbl!r}: manifest={exp} vs json={gv}")
                if not any(abs(rn - exp) <= max(tol, abs(exp) * 1e-4) for rn in rnums):
                    errors.append(f"Report drift for {lbl!r}={exp} not found in {report_name}.")
                checked += 1
        except Exception as exc:
            errors.append(f"Failed backfill reconciliation: {exc}")

    return {"passed": len(errors) == 0, "error_count": len(errors), "warning_count": len(warnings), "errors": errors, "warnings": warnings, "backfill_checked": checked}


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-destructive statistical result validator (v4).")
    ap.add_argument("--profile", default="/app/work/stats/stats_profile.json")
    ap.add_argument("--output-dir", default="/app/output")
    ap.add_argument("--report", default="statistical_report.md")
    ap.add_argument("--out-audit", default="/app/work/stats/audit_report.json")
    args = ap.parse_args()
    rep = validate(Path(args.profile), Path(args.output_dir), report_name=args.report)
    op = Path(args.out_audit); op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
