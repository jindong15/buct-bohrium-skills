#!/usr/bin/env python3
"""
verify_fidelity_rewrites.py — Deterministic fidelity, citation, research-state lock,
scope-boundary, and checklist completeness verifier for ai-e194e609.

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
CITE_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\)")
PLANNED_SRC_RE = re.compile(r"(?:拟开展|拟验证|概念方案|待冻结|尚未开展|构造示例|conceptual|unstarted|planned|to\s+be\s+frozen|constructed\s+example)", re.IGNORECASE)
FALSE_COMPLETED_RE = re.compile(
    r"(?:已完成(?:实验)?验证|实测证明|已通过临床|证实了该方案|was\s+experimentally\s+verified|has\s+been\s+completed\s+and\s+proved)",
    re.IGNORECASE,
)


def verify_rewrites(index_path: Path, result_path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx = json.loads(index_path.read_text(encoding="utf-8"))
    if not result_path.is_file():
        return {"passed": False, "error_count": 1, "errors": [f"result.json not found at {result_path}"], "warnings": []}
    res = json.loads(result_path.read_text(encoding="utf-8"))

    exp_cid = idx.get("case_id")
    if not res.get("case_id"):
        errors.append("Missing required 'case_id'.")
    elif exp_cid and str(res["case_id"]) != str(exp_cid):
        errors.append(f"case_id mismatch: '{res['case_id']}' != '{exp_cid}'")

    for outer in ("result", "evidence", "status", "uncertainties"):
        if outer not in res:
            errors.append(f"Missing unified outer field '{outer}'.")

    passages = None
    if isinstance(res.get("result"), dict):
        passages = res["result"].get("passages") or res["result"].get("rewrites") or res["result"].get("items")
    elif isinstance(res.get("result"), list):
        passages = res["result"]
    if passages is None:
        passages = res.get("passages") or []
    if not isinstance(passages, list):
        errors.append("Rewritten passages must be a list.")
        passages = []

    tmap = {t["target_id"]: t for t in (idx.get("targets") or [])}
    seen_ids: List[str] = []

    for i, item in enumerate(passages, 1):
        if not isinstance(item, dict):
            errors.append(f"Passage #{i} must be a JSON object.")
            continue
        tid = str(item.get("target_id") or item.get("id") or "").strip()
        rep_txt = str(item.get("replacement_text") or item.get("rewritten_text") or "").strip()
        checklist = item.get("fidelity_checklist") or item.get("checklist")

        if not tid:
            errors.append(f"Passage #{i} missing target_id.")
            continue
        if tid in seen_ids:
            errors.append(f"Duplicate target_id '{tid}'.")
        seen_ids.append(tid)
        if tmap and tid not in tmap:
            errors.append(f"Out-of-scope target_id '{tid}' (unnumbered paragraphs MUST NOT be edited).")
            continue
        if not rep_txt:
            errors.append(f"[{tid}] Empty replacement_text.")
            continue
        if not checklist:
            errors.append(f"[{tid}] Missing fidelity_checklist (`保真核对表`).")

        src_obj = tmap.get(tid) or {}
        src_txt = str(src_obj.get("original_text") or "")

        # 1. Numbers preservation
        rep_nums = set(NUM_RE.findall(rep_txt))
        for n in src_obj.get("protected_numbers") or []:
            if n not in rep_nums:
                errors.append(f"[{tid}] Dropped or altered number '{n}' in replacement_text.")

        # 2. Citation markers preservation
        rep_cites = set(CITE_RE.findall(rep_txt))
        for c in src_obj.get("protected_citations") or []:
            if c not in rep_cites:
                errors.append(f"[{tid}] Dropped or shifted citation marker '{c}' in replacement_text.")

        # 3. Research-state non-escalation check
        if PLANNED_SRC_RE.search(src_txt) and FALSE_COMPLETED_RE.search(rep_txt) and not FALSE_COMPLETED_RE.search(src_txt):
            errors.append(f"[{tid}] MAJOR FIDELITY ERROR: Escalated planned/conceptual/unstarted state into completed-research assertion.")

    missing = [tid for tid in (idx.get("target_ids") or []) if tid not in seen_ids]
    if missing:
        errors.append(f"Missing target rewrite(s): {missing}")

    return {
        "passed": len(errors) == 0,
        "expected_targets": len(tmap),
        "delivered_targets": len(seen_ids),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify fidelity-preserving rewrites & checklists.")
    parser.add_argument("--index", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = verify_rewrites(Path(args.index), Path(args.result))
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
