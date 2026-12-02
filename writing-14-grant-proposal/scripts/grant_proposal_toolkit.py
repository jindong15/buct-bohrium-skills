#!/usr/bin/env python3
"""
grant_proposal_toolkit.py — Grant material & organizer-workorder indexer +
7-element alignment, anti-hype, applicant-evidence honesty, and Harbor
output_contract auditor for Writing 14 (Grant Proposal Writing).

100% Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


HYPE_CLICHE_RE = re.compile(
    r"(?:国际领先|国内首创|世界首次|填补(?:国内外)?空白|开创性突破|史无前例)|\b(?:world[- ]first|internationally\s+leading|fills?\s+the\s+global\s+gap|unprecedented\s+breakthrough|groundbreaking)\b",
    re.IGNORECASE,
)
SEVEN_ELEMENTS = (
    "rationale",
    "scientific_questions",
    "objectives",
    "innovations",
    "technical_route",
    "foundation_feasibility",
    "deliverables_schedule",
)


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


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    workorder_path = next((p for p in files if "workorder" in p.name.lower() and p.suffix.lower() == ".json"), None)
    workorder = json.loads(workorder_path.read_text(encoding="utf-8", errors="replace")) if workorder_path else {}

    contract_keys = sorted(_extract_contract_keys(case_data))
    cit_keys: Set[str] = set()
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        if p.suffix.lower() == ".bib":
            cit_keys.update(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", p.read_text(encoding="utf-8", errors="replace")))
        elif p.suffix.lower() == ".json" and p != workorder_path:
            try:
                jd = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                items = jd if isinstance(jd, list) else (jd.get("references") or jd.get("papers") or [])
                if isinstance(items, list):
                    for it in items:
                        if isinstance(it, dict) and (it.get("key") or it.get("id")):
                            cit_keys.add(str(it.get("key") or it.get("id")))
            except Exception:
                pass

    index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "has_workorder": bool(workorder),
        "workorder_summary": workorder,
        "source_files": source_files,
        "available_citation_keys": sorted(cit_keys),
    }
    (out_dir / "grant_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Grant Proposal Material & Workorder Digest",
        f"- **Case ID**: `{index['case_id']}` | **Files ({len(source_files)})**: `{source_files}`",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        f"- **Organizer workorder detected**: `{bool(workorder)}`",
        f"- **Citation keys**: `{index['available_citation_keys']}`",
        "- **Ownership Guard**: Treat provided literature as EXTERNAL prior work unless explicitly owned by the applicant; list any missing applicant proof in `missing_applicant_evidence[]`.",
    ]
    if workorder:
        lines.append("\n## Organizer Workorder Constraints\n```json\n" + json.dumps(workorder, ensure_ascii=False, indent=2)[:1500] + "\n```")
    (out_dir / "grant_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(source_files), "has_workorder": bool(workorder), "digest_path": str(out_dir / "grant_digest.md")}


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
    if len(txt) < 60:
        errors.append("bundle missing substantive 'proposal_text'")

    # 1. Ban unverifiable hype clichés
    hype_hits = sorted(set(m.group(0) for m in HYPE_CLICHE_RE.finditer(txt)))
    if hype_hits:
        errors.append(f"Unverifiable grant hype cliché(s) detected (replace with concrete comparison vs prior work): {hype_hits}")

    # 2. Check 7 elements completeness
    se = bnd.get("seven_elements") or {}
    if isinstance(se, dict) and se:
        missing_el = [k for k in SEVEN_ELEMENTS if not se.get(k)]
        if missing_el:
            errors.append(f"Missing required grant element(s) in seven_elements: {missing_el}")
    else:
        errors.append("Missing 'seven_elements' dictionary covering all 7 proposal components.")

    # 3. Check 1-to-1 alignment_matrix (goal -> content -> route -> metric)
    matrix = bnd.get("alignment_matrix") or []
    if not isinstance(matrix, list) or not matrix:
        errors.append("Missing non-empty 'alignment_matrix[]' linking Objectives -> Contents -> Technical Route -> Metrics.")
    else:
        for i, row in enumerate(matrix, start=1):
            gid = row.get("goal_id") or f"G{i}"
            for req_k in ("objective", "content", "route_step", "metric"):
                if not str(row.get(req_k) or "").strip():
                    errors.append(f"[{gid}] alignment_matrix row missing '{req_k}' (broken 1-to-1 chain).")
            if not str(row.get("fallback_plan") or "").strip():
                warnings.append(f"[{gid}] alignment_matrix row missing 'fallback_plan' / risk mitigation.")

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
        "alignment_rows": len(matrix),
        "hype_hits": hype_hits,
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
    parser = argparse.ArgumentParser(description="Grant proposal 7-element & alignment auditor (Writing 14).")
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
