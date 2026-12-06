#!/usr/bin/env python3
"""
verify_terminology_outputs.py — Validates all 7 required outputs (terms.json,
pending.json, sources.json, evidence.json, changes.json, run-log.json, summary.md)
for challenge-4ca18f1d.

Pure Python 3.8+ stdlib. Exit code 0 on pass, 1 on failure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


REQUIRED_FILES = ["terms.json", "pending.json", "sources.json", "evidence.json", "changes.json", "run-log.json", "summary.md"]
VALID_PENDING_REASONS = {"missing", "unread", "access_failed", "concept_mismatch", "insufficient_evidence"}


def _norm(s: str) -> str:
    # Normalize full-width punctuation/ASCII and collapse whitespace for resilient verbatim matching
    trans = str.maketrans("，。；：（）［］【】“”‘’", ",.;:()[][]\"\"''")
    s = s.translate(trans)
    return re.sub(r"\s+", " ", s).strip().lower()


def _as_list(obj: Any, keys: tuple) -> List[Any]:
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in keys:
            if isinstance(obj.get(k), list):
                return obj[k]
    return []


def verify_bundle(parsed_path: Path, out_dir: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    parsed = json.loads(parsed_path.read_text(encoding="utf-8"))
    for fname in REQUIRED_FILES:
        fp = out_dir / fname
        if not fp.is_file() or fp.stat().st_size == 0:
            errors.append(f"Missing or empty required output file: {fname}")

    if errors:
        return {"passed": False, "error_count": len(errors), "errors": errors, "warnings": warnings}

    terms = _as_list(json.loads((out_dir / "terms.json").read_text(encoding="utf-8")), ("terms", "items", "entries"))
    pending = _as_list(json.loads((out_dir / "pending.json").read_text(encoding="utf-8")), ("pending", "items", "entries"))
    sources = _as_list(json.loads((out_dir / "sources.json").read_text(encoding="utf-8")), ("sources", "items"))
    ev_list = _as_list(json.loads((out_dir / "evidence.json").read_text(encoding="utf-8")), ("evidence", "items"))
    changes = _as_list(json.loads((out_dir / "changes.json").read_text(encoding="utf-8")), ("changes", "items"))
    run_log = json.loads((out_dir / "run-log.json").read_text(encoding="utf-8"))

    # 1. Check source deduplication (never count source_card + sources.json twice)
    seen_sids: List[str] = []
    for s in sources:
        sid = str(s.get("source_id") or s.get("id") or "")
        if sid in seen_sids:
            errors.append(f"Duplicate source_id '{sid}' in sources.json (double-counting prohibited).")
        seen_sids.append(sid)

    # 2. Check evidence verbatim grounding against source_cards + deduplicated_sources + existing_evidence
    corpus_parts = [c.get("text", "") for c in (parsed.get("source_cards") or [])]
    corpus_parts.append(json.dumps(parsed.get("deduplicated_sources") or [], ensure_ascii=False))
    if parsed.get("existing_evidence"):
        corpus_parts.append(json.dumps(parsed["existing_evidence"], ensure_ascii=False))
    card_corpus = _norm(" ".join(corpus_parts))

    ev_by_id: Dict[str, Dict[str, Any]] = {}
    for e in ev_list:
        eid = str(e.get("evidence_id") or e.get("id") or "").strip()
        quote = str(e.get("verbatim_quote") or e.get("quote") or "").strip()
        loc = str(e.get("locator") or "").strip()
        if not eid:
            errors.append("Evidence entry missing evidence_id.")
            continue
        ev_by_id[eid] = e
        if not quote or not loc:
            errors.append(f"Evidence '{eid}' missing verbatim_quote or locator.")
        elif card_corpus and _norm(quote) not in card_corpus:
            errors.append(f"Evidence '{eid}' verbatim_quote not found in supplied local sources: '{quote[:80]}'")
        if not str(e.get("read_scope") or "").strip():
            warnings.append(f"Evidence '{eid}' omits 'read_scope' (e.g., 'excerpt' / 'source_card_only').")

    # 3. Check terms schema & linked evidence
    term_ids = set()
    for i, t in enumerate(terms, 1):
        tid = str(t.get("id") or "").strip()
        if not tid:
            errors.append(f"Term #{i} missing stable id.")
            continue
        term_ids.add(tid)
        for req in ("zh", "en", "subfield", "definition", "usage_boundary", "status"):
            if not str(t.get(req) or "").strip():
                errors.append(f"Term '{tid}' missing required field '{req}'.")
        eids = t.get("evidence_ids") or []
        if not eids:
            errors.append(f"Term '{tid}' in terms.json has 0 evidence_ids (unverified terms belong in pending.json).")
        else:
            missing_ev = [eid for eid in eids if eid not in ev_by_id]
            if missing_ev:
                errors.append(f"Term '{tid}' references nonexistent evidence_id(s): {missing_ev}")

    # 4. Check pending.json reason codes & collect pending IDs
    pending_ids = set()
    for i, p in enumerate(pending, 1):
        pid = str(p.get("id") or p.get("original_id") or p.get("term_id") or "").strip()
        if pid:
            pending_ids.add(pid)
        reason = str(p.get("status_reason") or "").strip()
        if reason not in VALID_PENDING_REASONS:
            errors.append(f"Pending item #{i} invalid status_reason '{reason}'; expected one of {sorted(VALID_PENDING_REASONS)}")

    # 5. C03 maintenance checks: stable ID retention (including moved-to-pending & merge aliases) & change logging
    if parsed.get("mode") == "C03_MAINTAIN_UPDATE":
        old_terms = _as_list(parsed.get("existing_library"), ("terms", "items", "entries"))
        old_ids = {str(x.get("id")) for x in old_terms if isinstance(x, dict) and x.get("id")}
        accounted_in_changes = set()
        for c in changes:
            if not isinstance(c, dict):
                continue
            for key in ("merged_id", "source_id_old", "from_id", "old_id", "retired_id"):
                if c.get(key):
                    accounted_in_changes.add(str(c[key]))
            act = str(c.get("action") or c.get("type") or "").lower()
            if c.get("term_id") and any(w in act for w in ("merge", "retire", "pending", "move")):
                accounted_in_changes.add(str(c["term_id"]))
        lost_ids = sorted(old_ids - term_ids - pending_ids - accounted_in_changes)
        if lost_ids:
            errors.append(f"C03 maintenance silently dropped original term ID(s) without pending/merge record: {lost_ids}")
        if not changes:
            errors.append("C03 maintenance mode requires explicit change entries in changes.json.")

    if run_log.get("claimed_web_search") is True:
        errors.append("Offline run-log cannot claim web search was performed.")

    return {
        "passed": len(errors) == 0,
        "mode": parsed.get("mode"),
        "terms_count": len(terms),
        "pending_count": len(pending),
        "evidence_count": len(ev_by_id),
        "changes_count": len(changes),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify 7-file terminology builder outputs & provenance.")
    parser.add_argument("--parsed", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report", default=None)
    args = parser.parse_args()

    rep = verify_bundle(Path(args.parsed), Path(args.out_dir))
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.report:
        Path(args.report).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
