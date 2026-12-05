#!/usr/bin/env python3
"""
verify_revision_boundaries.py — Deterministic boundary-protection, fact-fidelity,
locked-span invariance, and Harbor DW01/DW02 contract validator (challenge-44dab433).

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on any boundary violation.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
PVAL_RE = re.compile(r"\bp\s*[<=>≤≥]\s*0?\.\d+\b", re.IGNORECASE)
DESIGN_BOUNDARY_RE = re.compile(
    r"(?:non-?randomized|observational|retrospective|cross-sectional|single-?center|pilot\s+study|small\s+sample|"
    r"非随机|观察性|回顾性|横断面|单中心|探索性研究|小样本)",
    re.IGNORECASE,
)
NEGATIVE_RESULT_RE = re.compile(
    r"(?:no\s+significant(?:\s+difference)?|not\s+statistically\s+significant|did\s+not\s+differ|null\s+result|"
    r"no\s+evidence\s+of|failed\s+to\s+reach\s+significance|无显著差异|未达(?:到)?统计学显著|阴性结果|未见显著改善|无明显相关性)",
    re.IGNORECASE,
)
STRAWMAN_RE = re.compile(
    r"(?:applicable\s+to\s+all\s+(?:cases|situations|populations)|universal(?:ly)?\s+valid|"
    r"适用于所有情况|在任何条件下均成立)",
    re.IGNORECASE,
)
UNGROUNDED_SPECULATION_RE = re.compile(
    r"(?:other\s+unmeasured\s+(?:confounders?|factors?)|unknown\s+confounding|"
    r"可能还存在(?:许多|其他)?未(?:测|知|报告)(?:混杂)?因素)",
    re.IGNORECASE,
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
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return keys


def verify_revision(
    analysis_path: Path,
    revision_path: Path,
    result_path: Optional[Path] = None,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    rev = json.loads(revision_path.read_text(encoding="utf-8"))

    orig_text = str(analysis.get("draft_text") or "")
    records_text = str(analysis.get("records_text") or "")
    revised_text = str(rev.get("revised_text") or "").strip()
    if not revised_text:
        errors.append("revised_text is empty.")

    inv = analysis.get("protected_invariants") or {}

    # 1. Design boundary retention check (error ONLY if all design markers vanish; warning on phrasing change)
    orig_design = {m.group(0).lower() for m in DESIGN_BOUNDARY_RE.finditer(orig_text)}
    rev_design = {m.group(0).lower() for m in DESIGN_BOUNDARY_RE.finditer(revised_text)}
    if orig_design and not rev_design:
        errors.append(f"All protected study-design boundary marker(s) deleted: {sorted(orig_design)}")
    elif orig_design - rev_design:
        warnings.append(f"Design boundary phrasing shifted ({sorted(orig_design - rev_design)} -> {sorted(rev_design)}); verify study-design limit remains intact.")

    # 2. Negative/null result retention check (error ONLY if all negative markers vanish; warning on equivalent phrasing)
    orig_neg = {m.group(0).lower() for m in NEGATIVE_RESULT_RE.finditer(orig_text)}
    rev_neg = {m.group(0).lower() for m in NEGATIVE_RESULT_RE.finditer(revised_text)}
    if orig_neg and not rev_neg:
        errors.append(f"All protected negative/null result marker(s) deleted or reversed: {sorted(orig_neg)}")
    elif orig_neg - rev_neg:
        warnings.append(f"Negative/null result phrasing shifted ({sorted(orig_neg - rev_neg)} -> {sorted(rev_neg)}); verify null finding remains explicit.")

    # 3. Quantitative & p-value preservation check (for values appearing in both study records & original draft)
    truth_nums = set(inv.get("numbers_in_records") or NUM_RE.findall(orig_text))
    orig_nums = set(NUM_RE.findall(orig_text)) & truth_nums
    rev_nums = set(NUM_RE.findall(revised_text))
    dropped_nums = sorted(orig_nums - rev_nums)
    if dropped_nums:
        errors.append(f"Study-backed numeric value(s) lost or altered during revision: {dropped_nums[:12]}")

    orig_pvals = {m.group(0).lower().replace(" ", "") for m in PVAL_RE.finditer(orig_text)}
    rev_pvals = {m.group(0).lower().replace(" ", "") for m in PVAL_RE.finditer(revised_text)}
    missing_pvals = sorted(orig_pvals - rev_pvals)
    if missing_pvals:
        errors.append(f"Statistical p-value(s) dropped in revision: {missing_pvals}")

    # 4. Locked / out-of-scope span invariance
    for idx, span in enumerate(analysis.get("locked_sections") or [], start=1):
        s_clean = span.strip()
        if s_clean and s_clean in orig_text and s_clean not in revised_text:
            errors.append(f"Locked / out-of-scope span #{idx} was modified or deleted: '{s_clean[:60]}...'")

    # 5. Residual ungrounded defensive boilerplate check
    rec_low = records_text.lower()
    for m in STRAWMAN_RE.finditer(revised_text):
        phrase = m.group(0)
        if not rec_low or phrase.lower() not in rec_low:
            warnings.append(f"Remaining strawman overclaim phrase in revised_text: '{phrase}'")
    for m in UNGROUNDED_SPECULATION_RE.finditer(revised_text):
        phrase = m.group(0)
        if not rec_low or phrase.lower() not in rec_low:
            warnings.append(f"Remaining ungrounded confounder speculation in revised_text: '{phrase}'")

    # 6. Grounded rationale check (edit evidence OR explicit honest no-op)
    is_unchanged = revised_text.strip() == orig_text.strip()
    evidence = rev.get("evidence") or rev.get("change_records") or []
    no_op_ok = bool(rev.get("no_op_justified"))
    if not is_unchanged and not evidence:
        errors.append("Manuscript was edited but no material-grounded 'evidence' / 'change_records' explanations were provided.")
    if is_unchanged and not no_op_ok and not evidence:
        warnings.append("Manuscript unchanged; set 'no_op_justified': true or explain preservation in 'evidence'.")

    # 7. Harbor DW02 / result.json contract validation
    mode = analysis.get("deliverable_mode", "DW01")
    checked_keys: Set[str] = set()
    if result_path and result_path.is_file():
        res = json.loads(result_path.read_text(encoding="utf-8"))
        case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
        exp_cid = analysis.get("case_id") or case_data.get("case_id") or case_data.get("id")
        if not res.get("case_id"):
            errors.append("result.json missing 'case_id'")
        elif exp_cid and str(res["case_id"]) != str(exp_cid):
            errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
        checked_keys = _extract_contract_keys(case_data)
        missing_ck = sorted(k for k in checked_keys if k not in res)
        if missing_ck:
            errors.append(f"result.json missing declared output_contract keys: {missing_ck}")
        if mode == "DW02":
            if not isinstance(res.get("result"), dict) or not str(res["result"].get("text") or "").strip():
                errors.append("DW02 result.json must contain non-empty result.text")
            for req in ("evidence", "status", "uncertainties"):
                if req not in res:
                    errors.append(f"DW02 result.json missing required field '{req}'")
    elif mode == "DW02":
        errors.append("DW02 mode requires /app/output/result.json.")

    return {
        "passed": len(errors) == 0,
        "deliverable_mode": mode,
        "unchanged_no_op": is_unchanged,
        "checked_contract_keys": sorted(checked_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify defensive-hedging revision preserves boundaries and contracts.")
    parser.add_argument("--analysis", required=True, help="analysis.json from analyze_defensive_hedging.py")
    parser.add_argument("--revision", required=True, help="revision_bundle.json")
    parser.add_argument("--result", default=None, help="Optional /app/output/result.json")
    parser.add_argument("--case", default=None, help="Optional /input/case.json")
    parser.add_argument("--out", default=None, help="Optional verification report path")
    args = parser.parse_args()

    rep = verify_revision(
        Path(args.analysis),
        Path(args.revision),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
