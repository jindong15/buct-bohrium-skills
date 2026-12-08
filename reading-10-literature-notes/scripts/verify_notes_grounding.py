#!/usr/bin/env python3
"""
verify_notes_grounding.py — Deterministic section-alignment, verbatim quote
back-linking, knowledge-point deduplication, Markdown export, and Harbor
output_contract validator for Reading 10 (Structured Notes).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower()).replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")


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
        elif isinstance(oc.get("fields"), list):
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


def export_markdown(notes: Dict[str, Any], out_path: Path) -> None:
    card = notes.get("paper_card") or {}
    lines = ["# Structured Paper Notes & Reusable Card", "", "## 1. Standardized Paper Card"]
    for field in ("research_question", "data_and_materials", "method_and_conditions", "key_findings", "limitations_and_preconditions"):
        if field in card:
            val = card[field]
            text = val.get("summary") if isinstance(val, dict) else (json.dumps(val, ensure_ascii=False) if not isinstance(val, str) else val)
            lines.append(f"- **{field}**: {text}")
    vb = card.get("verification_boundary") or {}
    if vb:
        lines.append(f"- **machine_verifiable**: {vb.get('machine_verifiable', [])}")
        lines.append(f"- **human_confirmation_required**: {vb.get('human_confirmation_required', [])}")
        lines.append(f"- **unreported**: {vb.get('unreported', [])}")

    lines.extend(["", "## 2. Section-Aligned Summaries"])
    for sec in notes.get("section_summaries") or []:
        lines.append(f"### {sec.get('heading', 'Section')}")
        if sec.get("purpose"):
            lines.append(f"- **Purpose**: {sec['purpose']}")
        for pt in sec.get("key_points") or []:
            lines.append(f"- {pt}")
        if sec.get("transition_to_next"):
            lines.append(f"- *Transition*: {sec['transition_to_next']}")
        lines.append("")

    lines.extend(["## 3. Searchable Knowledge Points"])
    for kp in notes.get("knowledge_points") or []:
        aliases = ", ".join(kp.get("aliases") or [])
        lines.append(f"- **`{kp.get('canonical_term')}`** [{kp.get('category', 'Concept')}]" + (f" (aliases: {aliases})" if aliases else "") + f": {kp.get('statement')}")
        if kp.get("preconditions"):
            lines.append(f"  - *Preconditions*: {kp['preconditions']}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def verify_notes(
    index_path: Path,
    notes_path: Optional[Path],
    result_path: Optional[Path],
    case_path: Optional[Path],
    export_md_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx = json.loads(index_path.read_text(encoding="utf-8"))
    res: Dict[str, Any] = json.loads(result_path.read_text(encoding="utf-8")) if (result_path and result_path.is_file()) else {}
    if notes_path and notes_path.is_file():
        notes = json.loads(notes_path.read_text(encoding="utf-8"))
    elif res:
        notes = res
    else:
        return {"passed": False, "error_count": 1, "errors": ["Must provide --notes or a valid --result containing notes fields."]}

    has_pdf = bool(idx.get("has_pdf_pages", False))
    para_map = {p["paragraph_id"]: p["verbatim_text"] for p in idx.get("paragraphs") or []}
    expected_secs = [s["heading"] for s in idx.get("sections") or []]

    verified_quotes = 0
    total_quotes = 0

    def check_evidence(label: str, ev_list: Any) -> None:
        nonlocal verified_quotes, total_quotes
        if not isinstance(ev_list, list) or not ev_list:
            errors.append(f"{label}: missing non-empty evidence back-links")
            return
        for i, ev in enumerate(ev_list):
            if not isinstance(ev, dict):
                errors.append(f"{label}.evidence[{i}]: must be an object")
                continue
            if not has_pdf and ev.get("page") is not None:
                errors.append(f"{label}.evidence[{i}]: fabricated PDF page={ev['page']} when has_pdf_pages=False")
            pid = str(ev.get("paragraph_id") or "").strip()
            quote = str(ev.get("quote") or "").strip()
            if pid not in para_map:
                errors.append(f"{label}.evidence[{i}]: paragraph_id '{pid}' not found in paper_index.json")
                continue
            total_quotes += 1
            if len(quote) >= 6 and _norm(quote) in _norm(para_map[pid]):
                verified_quotes += 1
            else:
                errors.append(f"{label}.evidence[{i}]: quote not verified in paragraph '{pid}': '{quote[:70]}'")

    # 1. Paper Card check
    card = notes.get("paper_card")
    if not isinstance(card, dict):
        errors.append("Missing 'paper_card' object")
    else:
        for req in ("research_question", "data_and_materials", "method_and_conditions", "key_findings", "limitations_and_preconditions"):
            if req not in card:
                errors.append(f"paper_card missing required field '{req}'")
            elif isinstance(card[req], dict) and card[req].get("status") != "unreported":
                check_evidence(f"paper_card.{req}", card[req].get("evidence"))
        if "verification_boundary" not in card:
            warnings.append("paper_card missing 'verification_boundary' (machine_verifiable vs human_confirmation_required)")

    # 2. Section-aligned summaries check
    sec_sums = notes.get("section_summaries") or []
    if not sec_sums:
        errors.append("Missing 'section_summaries' list")
    else:
        observed_headings = [str(s.get("heading") or "") for s in sec_sums]
        # Verify observed order is a subsequence / aligned order with expected_secs
        pos = -1
        for h in observed_headings:
            if h in expected_secs:
                nxt = expected_secs.index(h)
                if nxt < pos:
                    errors.append(f"Section order mismatch: '{h}' appeared out of paper section order")
                pos = nxt
        for i, s in enumerate(sec_sums):
            check_evidence(f"section_summaries[{i}]({s.get('heading')})", s.get("evidence"))

    # 3. Knowledge points deduplication (canonical_term + alias collision) & grounding
    kps = notes.get("knowledge_points") or []
    seen_canon: Set[str] = set()
    alias_owner: Dict[str, str] = {}
    for i, kp in enumerate(kps):
        term_raw = str(kp.get("canonical_term") or "")
        term = _norm(term_raw)
        if not term:
            errors.append(f"knowledge_points[{i}]: missing canonical_term")
        elif term in seen_canon:
            errors.append(f"knowledge_points[{i}]: duplicate canonical_term '{term_raw}'")
        elif term in alias_owner:
            errors.append(f"knowledge_points[{i}]: canonical_term '{term_raw}' collides with alias of '{alias_owner[term]}'")
        seen_canon.add(term)
        for al in (kp.get("aliases") or []):
            na = _norm(str(al))
            if not na:
                continue
            if na in seen_canon and na != term:
                errors.append(f"knowledge_points[{i}]: alias '{al}' collides with existing canonical_term")
            alias_owner.setdefault(na, term_raw)
        check_evidence(f"knowledge_points[{i}]({term_raw})", kp.get("evidence"))

    # 4. Harbor result.json contract check
    contract_keys: Set[str] = set()
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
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

    if export_md_path:
        export_markdown(notes, export_md_path)

    return {
        "passed": len(errors) == 0,
        "section_summary_count": len(sec_sums),
        "knowledge_point_count": len(kps),
        "verified_quotes": verified_quotes,
        "total_quotes": total_quotes,
        "quote_verification_rate": round(verified_quotes / max(1, total_quotes), 4),
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify structured paper notes grounding & export Markdown (v2).")
    parser.add_argument("--index", required=True)
    parser.add_argument("--notes", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--export-md", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = verify_notes(
        Path(args.index),
        Path(args.notes) if args.notes else None,
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.export_md) if args.export_md else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
