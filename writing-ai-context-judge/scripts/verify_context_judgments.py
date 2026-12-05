#!/usr/bin/env python3
"""
verify_context_judgments.py — Strict binary verdict, 100% candidate coverage,
no-rewrite boundary, quote grounding, and Harbor outer-contract verifier for ai-53cb5f80.

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


VALID_VERDICTS = {"应修改", "应保留"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_judgments(index_path: Path, result_path: Path) -> Dict[str, Any]:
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

    if isinstance(res.get("result"), dict) and any(k in res["result"] for k in ("rewritten_manuscript", "full_rewrite", "revised_document")):
        errors.append("Output must NOT rewrite the original manuscript (`不改写原文`).")

    # Locate candidate judgment array inside result or top-level
    judgments = None
    if isinstance(res.get("result"), dict):
        judgments = res["result"].get("judgments") or res["result"].get("candidates") or res["result"].get("items")
    elif isinstance(res.get("result"), list):
        judgments = res["result"]
    if judgments is None:
        judgments = res.get("judgments") or res.get("candidates") or []

    if not isinstance(judgments, list):
        errors.append("Judgments must be a list.")
        judgments = []

    expected_ids = idx.get("candidate_ids") or []
    full_source_norm = _norm(" ".join(p.get("text", "") for p in (idx.get("paragraphs") or [])) + " " + " ".join(c.get("paragraph_text", "") for c in (idx.get("candidates") or [])))

    seen_ids: List[str] = []
    for i, item in enumerate(judgments, 1):
        if not isinstance(item, dict):
            errors.append(f"Judgment #{i} must be a dict.")
            continue
        cid = str(item.get("candidate_id") or item.get("id") or "").strip()
        verdict = str(item.get("verdict") or item.get("judgment") or "").strip()
        feat = str(item.get("observed_feature") or item.get("feature") or "").strip()
        ctx_fn = str(item.get("context_function") or "").strip()
        ev = str(item.get("traceable_evidence") or item.get("evidence") or "").strip()
        direction = str(item.get("handling_direction") or item.get("direction") or "").strip()

        if not cid:
            errors.append(f"Judgment #{i} missing 'candidate_id'.")
            continue
        if cid in seen_ids:
            errors.append(f"Duplicate judgment for candidate '{cid}'.")
        seen_ids.append(cid)

        if expected_ids and cid not in expected_ids:
            errors.append(f"Out-of-scope candidate ID '{cid}' (must NOT extend candidate range).")

        if verdict not in VALID_VERDICTS:
            errors.append(f"[{cid}] Verdict must be strictly '应修改' or '应保留', got '{verdict}'.")
        if not feat:
            errors.append(f"[{cid}] Missing 'observed_feature'.")
        if not ctx_fn:
            errors.append(f"[{cid}] Missing 'context_function'.")
        if not ev:
            errors.append(f"[{cid}] Missing 'traceable_evidence'.")
        if not direction:
            errors.append(f"[{cid}] Missing 'handling_direction'.")

        # Quote grounding check when traceable_evidence contains quoted snippet
        m_quote = re.search(r"[\"“]([^\"”]{8,100})[\"”]", ev)
        if m_quote and full_source_norm and _norm(m_quote.group(1)) not in full_source_norm:
            warnings.append(f"[{cid}] Quoted phrase in traceable_evidence did not match DOCX text verbatim; verify exact quote.")

        # R3/S2 quality warnings (non-blocking)
        if verdict == "应修改" and direction and not re.search(r"保留|不可丢失|不删|retain|preserve|keep", direction, re.I):
            warnings.append(f"[{cid}] '应修改' handling_direction should state what factual/evidential content must be preserved.")
        if verdict == "应保留" and direction and len(direction) < 12:
            warnings.append(f"[{cid}] '应保留' handling_direction is brief (<12 chars); specify the protected academic function.")

    if expected_ids:
        missing = [x for x in expected_ids if x not in seen_ids]
        if missing:
            errors.append(f"Missing judgment(s) for candidate ID(s): {missing}")

    return {
        "passed": len(errors) == 0,
        "expected_candidates": len(expected_ids),
        "judged_candidates": len(seen_ids),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify strict binary contextual editing judgments.")
    parser.add_argument("--index", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = verify_judgments(Path(args.index), Path(args.result))
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
