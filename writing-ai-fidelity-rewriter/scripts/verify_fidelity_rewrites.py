#!/usr/bin/env python3
"""
verify_fidelity_rewrites.py (v4) — Deterministic fidelity, citation, research-state lock,
scope-boundary, and checklist completeness verifier for ai-e194e609.

Hard errors block only unambiguous violations (missing/extra target IDs, empty prose,
missing checklist, dropped substantive numbers/citations, unambiguous planned->completed
falsification). Dropped bare single-digit integers (e.g. from cleaning enumerated lists),
causal-cue shifts, exception-cue reminders, and residual AI-bloat wrappers emit non-blocking
warnings so the executing agent is never trapped in false-positive verification loops.

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
CITE_RE = re.compile(
    r"\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]"
    r"|\([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.?|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?,?\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.?|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?,?\s*(?:19|20)\d{2}[a-z]?)*\)"
    r"|[（(][\u4e00-\u9fff]{2,8}(?:等|和[\u4e00-\u9fff]{2,6})?[，,]\s*(?:19|20)\d{2}[a-z]?(?:[；;][\u4e00-\u9fff]{2,8}(?:等)?[，,]\s*(?:19|20)\d{2}[a-z]?)*[）)]"
)
PLANNED_SRC_RE = re.compile(
    r"(?:拟开展|拟验证|概念方案|待冻结|尚未开展|暂未|构造示例|假定情形|计划|conceptual|unstarted|planned|proposed|to\s+be\s+frozen|constructed\s+example|illustrative|hypothetical)",
    re.IGNORECASE,
)
FALSE_COMPLETED_RE = re.compile(
    r"(?:已完成(?:实验)?验证|实测证明|已通过临床|证实了该方案|"
    r"was\s+experimentally\s+verified|has\s+been\s+completed\s+and\s+proved|"
    r"empirically\s+verified|confirmed\s+experimentally|validated\s+in\s+practice)",
    re.IGNORECASE,
)
CORRELATIONAL_RE = re.compile(r"(?:相关|关联|伴随|associated\s+with|correlated\s+with|related\s+to|co-occur)", re.IGNORECASE)
CAUSAL_RE = re.compile(r"(?:导致|引起|致使|决定了|证明了因果|caused|led\s+to|resulted\s+in|proved\s+that|determined\s+that)", re.IGNORECASE)
NEG_EXC_RE = re.compile(r"(?:除[^，。]{1,20}外|除了|例外|不同于|除外|未|并不|非|零模型|except|exception|other\s+than|unlike|null\s+model|not|no|without|neither|nor)", re.IGNORECASE)
RESIDUAL_BLOAT_RE = re.compile(
    r"(?:值得注意的是|显而易见|It\s+is\s+worth\s+noting(?:\s+that)?|Moreover,\s*it\s+is\s+important\s+to\s+emphasize)",
    re.IGNORECASE,
)


def _detect_lang(text: str) -> str:
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    return "zh" if zh >= en * 0.25 else "en"


def _checklist_ok(chk: Any) -> bool:
    if isinstance(chk, dict):
        return any(str(v).strip() for v in chk.values())
    if isinstance(chk, list):
        return any(str(x).strip() for x in chk)
    if isinstance(chk, str):
        return len(chk.strip()) >= 10
    return False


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
        kept = bool(item.get("kept_unchanged_with_reason"))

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
        if not _checklist_ok(checklist):
            errors.append(f"[{tid}] Missing or incomplete fidelity_checklist (`保真核对表`).")

        src_obj = tmap.get(tid) or {}
        src_txt = str(src_obj.get("original_text") or "")

        if kept and not str(item.get("keep_reason") or "").strip():
            warnings.append(f"[{tid}] kept_unchanged_with_reason=true without explicit keep_reason.")
        if not kept and src_txt and rep_txt.strip() == src_txt.strip():
            warnings.append(f"[{tid}] replacement_text is identical to original_text while kept_unchanged_with_reason=false.")

        # 1. Substantive numbers preservation (hard error); small bare single-digit integers -> non-blocking warning
        rep_nums = set(NUM_RE.findall(rep_txt))
        if "protected_substantive_numbers" in src_obj:
            sub_nums = src_obj.get("protected_substantive_numbers") or []
            small_nums = src_obj.get("list_or_small_numbers") or []
        else:
            raw_nums = src_obj.get("protected_numbers") or []
            sub_nums = [n for n in raw_nums if "." in n or "%" in n or len(n.lstrip("+-")) >= 2]
            small_nums = [n for n in raw_nums if n not in sub_nums]

        for n in sub_nums:
            if n not in rep_nums:
                errors.append(f"[{tid}] Dropped or altered substantive number '{n}' in replacement_text.")
        for n in small_nums:
            if n not in rep_nums:
                warnings.append(f"[{tid}] Small/list number '{n}' absent in replacement_text (ok if enumerated AI list wrapper was converted to prose).")

        # 2. Citation markers preservation (hard error)
        rep_cites = set(CITE_RE.findall(rep_txt))
        for c in src_obj.get("protected_citations") or []:
            if c not in rep_cites:
                errors.append(f"[{tid}] Dropped or shifted citation marker '{c}' in replacement_text.")

        # 3. Unambiguous planned -> completed falsification (hard error)
        if PLANNED_SRC_RE.search(src_txt) and FALSE_COMPLETED_RE.search(rep_txt) and not FALSE_COMPLETED_RE.search(src_txt):
            errors.append(f"[{tid}] MAJOR FIDELITY ERROR: Escalated planned/conceptual/unstarted state into completed-research assertion.")

        # 4. Heuristic advisory warnings (non-blocking)
        if CORRELATIONAL_RE.search(src_txt) and not CAUSAL_RE.search(src_txt) and CAUSAL_RE.search(rep_txt):
            warnings.append(f"[{tid}] Heuristic warning: correlational source phrasing may have shifted toward causal phrasing; verify fidelity.")

        if src_obj.get("exception_cues") and not NEG_EXC_RE.search(rep_txt):
            warnings.append(f"[{tid}] Heuristic warning: verify exception/contrast cue ({src_obj['exception_cues']}) is still preserved.")

        if not kept and RESIDUAL_BLOAT_RE.search(rep_txt):
            warnings.append(f"[{tid}] Residual AI-bloat wrapper detected in replacement_text; tighten phrasing directly.")

        src_lang = src_obj.get("lang")
        if src_lang and len(rep_txt) > 20 and _detect_lang(rep_txt) != src_lang:
            warnings.append(f"[{tid}] Heuristic warning: language detected '{_detect_lang(rep_txt)}' differs from source '{src_lang}'.")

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
    parser = argparse.ArgumentParser(description="Verify fidelity-preserving rewrites & checklists (v4).")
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
