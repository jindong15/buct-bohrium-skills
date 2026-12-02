#!/usr/bin/env python3
"""
proposal_planner_toolkit.py — Thesis proposal / research plan constraint indexer,
milestone schedule & DAG feasibility verifier, risk-register auditor, and Harbor
output_contract validator for Writing 15.

100% Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        if isinstance(oc.get("fields"), list):
            for it in oc["fields"]:
                if isinstance(it, str):
                    keys.add(it)
                elif isinstance(it, dict) and isinstance(it.get("name"), str):
                    keys.add(it["name"])
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def _detect_duration_months(blob: str) -> Optional[int]:
    m = re.search(r"(\d{1,2})\s*(?:months?|个月)", blob, re.IGNORECASE)
    if m:
        return int(m.group(1))
    y = re.search(r"(\d)\s*(?:years?|年)", blob, re.IGNORECASE)
    if y:
        return int(y.group(1)) * 12
    return None


def _has_cycle(nodes: Dict[str, List[str]]) -> bool:
    state: Dict[str, int] = {}

    def dfs(u: str) -> bool:
        state[u] = 1
        for v in nodes.get(u, []):
            if v not in nodes:
                continue
            if state.get(v, 0) == 1:
                return True
            if state.get(v, 0) == 0 and dfs(v):
                return True
        state[u] = 2
        return False

    return any(state.get(n, 0) == 0 and dfs(n) for n in nodes)


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    blobs = [json.dumps(case_data, ensure_ascii=False)]
    cit_keys: Set[str] = set()
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        if p.suffix.lower() in (".md", ".txt", ".json", ".bib"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            blobs.append(txt)
            if p.suffix.lower() == ".bib":
                cit_keys.update(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", txt))

    detected_months = _detect_duration_months("\n".join(blobs))
    index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "detected_duration_months": detected_months,
        "source_files": source_files,
        "available_citation_keys": sorted(cit_keys),
    }
    (out_dir / "proposal_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Thesis Proposal & Research Plan Digest",
        f"- **Case ID**: `{index['case_id']}` | **Files ({len(source_files)})**: `{source_files}`",
        f"- **Detected Duration Constraint**: `{detected_months or 'check task.md/case.json'}` months",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        f"- **Citation keys**: `{index['available_citation_keys']}`",
    ]
    (out_dir / "proposal_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(source_files), "detected_duration_months": detected_months, "digest_path": str(out_dir / "proposal_digest.md")}


def run_verify(
    index_path: Path,
    bundle_path: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx = json.loads(index_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))
    txt = str(bnd.get("proposal_text") or "").strip()
    if len(txt) < 20:
        errors.append("bundle missing substantive 'proposal_text'")

    # 1. Core elements presence
    for req in ("research_questions", "objectives", "technical_route", "expected_deliverables"):
        if not bnd.get(req):
            errors.append(f"bundle missing non-empty '{req}'")

    # 2. Schedule bounds & dependency DAG check
    max_m = bnd.get("max_duration_months") or idx.get("detected_duration_months")
    milestones = bnd.get("milestones") or []
    if not isinstance(milestones, list) or not milestones:
        errors.append("bundle missing non-empty 'milestones[]'")
    else:
        dep_graph: Dict[str, List[str]] = {}
        ms_map: Dict[str, Dict[str, Any]] = {}
        for i, ms in enumerate(milestones, start=1):
            mid = str(ms.get("id") or f"M{i}")
            ms_map[mid] = ms
            dep_graph[mid] = [str(d) for d in (ms.get("depends_on") or [])]
            sm, em = ms.get("start_month"), ms.get("end_month")
            if not isinstance(sm, (int, float)) or not isinstance(em, (int, float)):
                errors.append(f"[{mid}] Milestone missing numeric start_month/end_month.")
                continue
            if sm < 1 or em < sm:
                errors.append(f"[{mid}] Invalid month range [{sm}, {em}].")
            if max_m and em > max_m:
                errors.append(f"[{mid}] end_month ({em}) exceeds project duration constraint ({max_m} months).")
        if _has_cycle(dep_graph):
            errors.append("Milestone dependency graph contains a cycle (infeasible schedule).")
        for mid, deps in dep_graph.items():
            sm = ms_map[mid].get("start_month")
            for d in deps:
                if d not in ms_map:
                    errors.append(f"[{mid}] depends_on unknown milestone '{d}'.")
                elif isinstance(sm, (int, float)) and isinstance(ms_map[d].get("end_month"), (int, float)):
                    if sm < ms_map[d]["end_month"]:
                        warnings.append(f"[{mid}] starts (M{sm}) before predecessor '{d}' ends (M{ms_map[d]['end_month']}); confirm overlap is intentional.")

    # 3. Actionable risk register audit
    risks = bnd.get("risk_register") or []
    if not isinstance(risks, list) or not risks:
        errors.append("bundle missing non-empty 'risk_register[]'")
    else:
        for i, rk in enumerate(risks, start=1):
            for field in ("category", "risk", "trigger_signal", "fallback_plan", "decision_point"):
                if not str(rk.get(field) or "").strip():
                    errors.append(f"[Risk#{i}] missing required field '{field}'.")

    # 4. Zero hallucinated citations
    valid_cites: Set[str] = set(idx.get("available_citation_keys") or [])
    if valid_cites:
        cited = set(re.findall(r"@([A-Za-z0-9_:\-.]+)", txt))
        bad = sorted(k for k in cited if k not in valid_cites)
        if bad:
            errors.append(f"Hallucinated citation key(s) in proposal_text: {bad}")

    # 5. Harbor output_contract verification
    contract_keys: Set[str] = set()
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
            res = json.loads(result_path.read_text(encoding="utf-8"))
            case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
            exp_cid = case_data.get("case_id") or case_data.get("id")
            if not res.get("case_id"):
                errors.append("result.json missing 'case_id'")
            elif exp_cid and str(res["case_id"]) != str(exp_cid):
                errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
            contract_keys = _extract_contract_keys(case_data)
            missing_c = sorted(k for k in contract_keys if k not in res)
            if missing_c:
                errors.append(f"result.json missing output_contract fields: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    rep = {
        "passed": len(errors) == 0,
        "milestones_checked": len(milestones),
        "risks_checked": len(risks),
        "max_duration_months": max_m,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Research proposal schedule, DAG, and risk auditor (Writing 15).")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--index", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        print(json.dumps(run_inspect(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.index), Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
