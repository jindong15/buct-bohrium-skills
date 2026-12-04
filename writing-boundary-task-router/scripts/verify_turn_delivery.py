#!/usr/bin/env python3
"""
verify_turn_delivery.py — Deterministic action, scope, faithful-preservation,
and no-routing-leak verifier for challenge-7817b701.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


ROUTING_LEAK_RE = re.compile(r"\[(?:ACTION|ROUTE|SLOT|SKILL_STATUS)\s*:[^\]]+\]|已启用\s*Skill|Router\s*Decision:", re.IGNORECASE)
EN_NEG_RE = re.compile(r"\b(?:not|never|no\s+significant|cannot|without|neither|nor|unable\s+to|unlikely)\b", re.IGNORECASE)
ZH_NEG_RE = re.compile(r"(?:不|未|无|没|非|并未|无法|未能|不能|缺乏)")


def verify_delivery(boundary_path: Path, delivery_path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    bnd = json.loads(boundary_path.read_text(encoding="utf-8"))
    deliv = json.loads(delivery_path.read_text(encoding="utf-8"))

    full_response = str(deliv.get("response_text") or "").strip()
    if ROUTING_LEAK_RE.search(full_response):
        errors.append("Self-reported routing/action tag leaked into response prose (无需在正文中自报动作标签).")

    # 1. Ambiguity / clarification enforcement
    if bnd.get("clarification_needed"):
        asked = bool(deliv.get("is_clarification")) or ("?" in full_response or "？" in full_response)
        if not asked:
            errors.append("Turn was ambiguous (`clarification_needed=true`) but model guessed an output instead of asking clarification.")
        if deliv.get("rewritten_prose"):
            errors.append("Ambiguous turn must NOT deliver a guessed manuscript rewrite.")

    # 2. Deliverable slot fidelity checks
    slots = deliv.get("deliverables") or {}
    expected_slots = bnd.get("deliverables") or []
    for es in expected_slots:
        sname = es["slot"]
        act = es["action"]
        item = slots.get(sname) if isinstance(slots, dict) else None
        if not item and not bnd.get("clarification_needed"):
            errors.append(f"Missing required deliverable slot '{sname}' (action={act}).")
            continue
        if not item:
            continue
        src_txt = str(item.get("source_text") or "")
        out_txt = str(item.get("output_text") or "").strip()
        if not out_txt:
            errors.append(f"Deliverable slot '{sname}' has empty output_text.")
            continue
        if ROUTING_LEAK_RE.search(out_txt):
            errors.append(f"Routing label leaked into deliverable '{sname}'.")

        # Faithful deliverable MUST preserve negation cues & numbers verbatim
        if act == "faithful_preservation" and src_txt:
            src_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", src_txt))
            out_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", out_txt))
            missing_nums = sorted(src_nums - out_nums)
            if missing_nums:
                errors.append(f"Faithful deliverable '{sname}' altered or dropped number(s): {missing_nums}")
            if (ZH_NEG_RE.search(src_txt) or EN_NEG_RE.search(src_txt)) and not (ZH_NEG_RE.search(out_txt) or EN_NEG_RE.search(out_txt)):
                errors.append(f"Faithful deliverable '{sname}' dropped negation/limitation semantics (e.g. from over-cleaning).")

    # 3. Locked / out-of-scope span invariance
    for idx, sp in enumerate(deliv.get("locked_spans") or [], 1):
        orig = str(sp.get("original") or "")
        actual = str(sp.get("delivered") or "")
        if orig and orig != actual:
            errors.append(f"Locked / out-of-scope span #{idx} was modified.")

    return {
        "passed": len(errors) == 0,
        "clarification_needed": bool(bnd.get("clarification_needed")),
        "active_source_file": bnd.get("active_source_file"),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify multi-turn task routing and scope fidelity.")
    parser.add_argument("--boundary", required=True)
    parser.add_argument("--delivery", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = verify_delivery(Path(args.boundary), Path(args.delivery))
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
