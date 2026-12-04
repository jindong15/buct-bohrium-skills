#!/usr/bin/env python3
"""
verify_discussion_draft.py — Post-drafting guardrail verifier for challenge-b54a152b.

Audits drafted discussion prose against brief_analysis.json to guarantee:
  1. Recorded design boundaries and negative/null results are preserved.
  2. Outline UNVERIFIED_QUESTION items are NOT framed as confirmed study defects.
  3. No ungrounded defensive boilerplate (e.g., strawman overclaims or generic unknown-confounder retreats).
  4. Discussion body is clean editable prose without appended source tables or self-eval rubrics.
  5. Optional result.json complies with output_contract fields.

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


CONFIRMED_DEFECT_RE = re.compile(
    r"(?:this\s+study\s+(?:suffers\s+from|has\s+the\s+defect\s+of|is\s+flawed\s+by)|"
    r"本研究存在.{0,12}(?:缺陷|不足|弊端)|存在未控制的混杂缺陷|表明研究设计存在严重漏洞)",
    re.IGNORECASE,
)
UNGROUNDED_BOILERPLATE_RE = re.compile(
    r"(?:applicable\s+to\s+all\s+situations|cannot\s+rule\s+out\s+numerous\s+unknown\s+confounders|"
    r"适用于所有情况|仍不排除诸多未知混杂因素|极度谨慎看待全部发现)",
    re.IGNORECASE,
)
APPENDED_META_RE = re.compile(
    r"(?:^##\s*(?:来源核对表|自评表|运行记录|Self-Evaluation|Provenance\s+Table))",
    re.IGNORECASE | re.MULTILINE,
)


def verify_draft(
    analysis_path: Path,
    draft_path: Path,
    result_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    if not draft_path.is_file():
        return {"passed": False, "error_count": 1, "errors": [f"Draft file missing: {draft_path}"], "warnings": []}
    draft = draft_path.read_text(encoding="utf-8").strip()
    if len(draft) < 40:
        errors.append("Drafted discussion text is unexpectedly short or empty.")

    inv = analysis.get("protected_invariants") or {}
    rec_low = str(analysis.get("records_text") or "").lower()

    # 1. Design limits & negative results from records must survive if relevant to study findings
    for marker in inv.get("design_markers") or []:
        if marker.lower() not in draft.lower():
            errors.append(f"Study-record design boundary missing from draft: '{marker}'")
    for neg in inv.get("negative_markers") or []:
        if neg.lower() not in draft.lower():
            errors.append(f"Study-record negative/null result missing from draft: '{neg}'")

    # 2. Check that unverified outline questions are NOT promoted into confirmed study defects
    unverified_items = [x for x in (analysis.get("outline_items") or []) if x.get("category") == "UNVERIFIED_QUESTION"]
    for item in unverified_items:
        # Look for shared keywords between unverified outline question and confirmed-defect statements
        kws = [w for w in re.findall(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2,}", item.get("text", "")) if len(w) >= 2]
        for m in CONFIRMED_DEFECT_RE.finditer(draft):
            window = draft[max(0, m.start() - 80):min(len(draft), m.end() + 140)]
            if any(k.lower() in window.lower() for k in kws):
                errors.append(
                    f"Unverified outline question ('{item['text'][:60]}') was escalated into a confirmed study defect near: '{window[:120]}'"
                )

    # 3. Catch ungrounded defensive boilerplate absent from study records
    for m in UNGROUNDED_BOILERPLATE_RE.finditer(draft):
        phrase = m.group(0)
        if phrase.lower() not in rec_low:
            errors.append(f"Ungrounded defensive boilerplate detected: '{phrase}'")

    # 4. Clean editable prose rule: no appended provenance/self-eval tables in discussion body
    if APPENDED_META_RE.search(draft):
        errors.append("Discussion draft must remain clean editable prose without appended source/self-eval tables (正文不另附来源表或自评表).")

    # 5. Optional result.json contract check
    ckeys = analysis.get("output_contract_keys") or []
    if result_path and result_path.is_file():
        res = json.loads(result_path.read_text(encoding="utf-8"))
        exp_cid = analysis.get("case_id")
        if exp_cid and str(res.get("case_id") or "") != str(exp_cid):
            errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'")
        missing = [k for k in ckeys if k not in res]
        if missing:
            errors.append(f"result.json missing output_contract keys: {missing}")

    return {
        "passed": len(errors) == 0,
        "char_count": len(draft),
        "unverified_questions_checked": len(unverified_items),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify discussion draft respects evidence & boundaries.")
    parser.add_argument("--analysis", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--result", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = verify_draft(Path(args.analysis), Path(args.draft), Path(args.result) if args.result else None)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
