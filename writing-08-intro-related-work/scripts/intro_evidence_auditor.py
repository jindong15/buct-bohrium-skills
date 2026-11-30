#!/usr/bin/env python3
"""
intro_evidence_auditor.py — Evidence-bank indexer and deterministic citation,
taxonomy-grouping, gap-derivation & contribution-alignment auditor for
Writing 08 (Introduction & Related Work Writing).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


CITE_KEY_RE = re.compile(r"\[@([A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*)\]|\\cite[a-z]*\{([^}]+)\}")
CLICHE_RE = re.compile(r"\b(?:in\s+recent\s+years,?\s+[^.]{0,50}(?:widespread\s+attention|rapid\s+development|attracted\s+great\s+interest)|with\s+the\s+rapid\s+development\s+of)\b|近年来.{0,20}(?:受到广泛关注|发展迅速)", re.IGNORECASE)


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        if isinstance(oc.get("properties"), dict):
            keys.update(oc["properties"].keys())
        if isinstance(oc.get("fields"), dict):
            keys.update(oc["fields"].keys())
    return keys


def run_index(input_dir: Path, out_path: Path) -> Dict[str, Any]:
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}

    citation_keys: Set[str] = set()
    literature_items: List[Dict[str, Any]] = []
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        if p.suffix.lower() == ".bib":
            raw = p.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", raw):
                k = m.group(1).strip()
                citation_keys.add(k)
                literature_items.append({"key": k, "source_file": rel})
        elif p.suffix.lower() == ".json":
            data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            items = []
            if isinstance(data, dict):
                for lk in ("references", "literature", "related_papers", "papers", "citations"):
                    if isinstance(data.get(lk), list):
                        items.extend(data[lk])
            elif isinstance(data, list):
                items = data
            for it in items:
                if isinstance(it, dict):
                    k = str(it.get("key") or it.get("id") or it.get("cite_key") or "").strip()
                    if k:
                        citation_keys.add(k)
                        literature_items.append({"key": k, "title": it.get("title"), "year": it.get("year"), "source_file": rel})

    bank = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "source_files": source_files,
        "available_citation_keys": sorted(citation_keys),
        "literature_count": len(citation_keys),
        "literature_items": literature_items,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bank, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"source_files": len(source_files), "available_citation_keys": len(citation_keys)}


def run_verify(bank_path: Path, bundle_path: Path, result_path: Optional[Path], case_path: Optional[Path], out_path: Optional[Path]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))
    valid_keys = set(bank.get("available_citation_keys") or [])
    valid_files = set(bank.get("source_files") or [])

    text = str(bnd.get("manuscript_text") or "").strip()
    if len(text) < 100:
        errors.append("manuscript_text is missing or too short (<100 chars)")

    # 1. Citation key grounding check (zero fabricated citations)
    used_keys: Set[str] = set()
    for m in CITE_KEY_RE.finditer(text):
        if m.group(1):
            for part in m.group(1).split(";"):
                used_keys.add(part.strip().lstrip("@"))
        elif m.group(2):
            for part in m.group(2).split(","):
                used_keys.add(part.strip())

    if valid_keys:
        hallucinated = sorted(k for k in used_keys if k not in valid_keys)
        if hallucinated:
            errors.append(f"Hallucinated citation key(s) not in evidence_bank.json: {hallucinated}")
        if not used_keys:
            warnings.append("No [@key] or \\cite{key} markers detected in manuscript_text; verify claim-level citation binding.")

    # 2. Cliché opening check
    if CLICHE_RE.search(text[:500]):
        warnings.append("Opening contains generic filler phrasing ('In recent years... widespread attention'); tighten to concrete technical problem.")

    # 3. Related Work taxonomy grouping check (>= 2 routes/dimensions)
    tax = bnd.get("related_work_taxonomy") or []
    if not isinstance(tax, list) or len(tax) < 2:
        errors.append("related_work_taxonomy must group literature into at least 2 thematic routes/dimensions (not a chronological list).")
    else:
        for i, grp in enumerate(tax):
            if not grp.get("group_name") or not grp.get("shared_limitations"):
                errors.append(f"related_work_taxonomy[{i}] missing 'group_name' or 'shared_limitations'")
            for ck in (grp.get("cited_keys") or []):
                if valid_keys and ck not in valid_keys:
                    errors.append(f"related_work_taxonomy[{i}] references unknown citation key '{ck}'")

    # 4. Research gap derivation check
    gap = bnd.get("gap_derivation")
    if not isinstance(gap, dict) or not gap.get("gap_statement") or not gap.get("derived_from_keys"):
        errors.append("gap_derivation must state 'gap_statement' and 'derived_from_keys' linking back to cited limitations.")
    elif valid_keys:
        bad_gap_keys = [k for k in gap.get("derived_from_keys", []) if k not in valid_keys]
        if bad_gap_keys:
            errors.append(f"gap_derivation cites unknown keys: {bad_gap_keys}")

    # 5. 1-to-1 Contribution-to-Evidence alignment check
    contribs = bnd.get("contributions_map") or []
    if not isinstance(contribs, list) or not contribs:
        errors.append("Missing non-empty 'contributions_map' mapping each contribution 1-to-1 to input methods/results/figures.")
    else:
        for i, c in enumerate(contribs):
            if not c.get("contribution") or not c.get("evidence_source"):
                errors.append(f"contributions_map[{i}] missing 'contribution' or 'evidence_source'")
            if c.get("verified_in_input") is False:
                warnings.append(f"contributions_map[{i}] flagged unverified in input; ensure it is marked as author-confirmation item.")

    # 6. Harbor contract check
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
                errors.append(f"result.json missing output_contract keys: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    rep = {
        "passed": len(errors) == 0,
        "used_citation_keys": sorted(used_keys),
        "citation_coverage_ratio": round(len(used_keys & valid_keys) / max(1, len(valid_keys)), 3) if valid_keys else None,
        "taxonomy_group_count": len(tax) if isinstance(tax, list) else 0,
        "contribution_count": len(contribs) if isinstance(contribs, list) else 0,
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
    parser = argparse.ArgumentParser(description="Index corpus & audit Introduction / Related Work drafts.")
    parser.add_argument("--mode", required=True, choices=["index", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--evidence-bank", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "index":
        print(json.dumps(run_index(Path(args.input_dir), Path(args.out)), ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.evidence_bank), Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
