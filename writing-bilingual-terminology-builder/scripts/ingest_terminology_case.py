#!/usr/bin/env python3
"""
ingest_terminology_case.py — Mode detector (C01 audit / C02 build / C03 maintain),
source deduplicator (sources.json <-> source-cards/ + same-paper DOI/title groups),
and compact term_digest.md builder for challenge-4ca18f1d.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8", errors="replace"))


def _norm_key(val: Any) -> str:
    return re.sub(r"[\W_]+", "", str(val or "").strip().lower())


def ingest_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())

    def find_file(name: str) -> Path | None:
        return next((p for p in files if p.name.lower() == name.lower()), None)

    case_path = find_file("input.json") or find_file("case.json")
    case_data = _load_json(case_path) if case_path else {}

    existing_lib_p = find_file("existing-library.json")
    existing_ev_p = find_file("existing-evidence.json")
    brief_p = find_file("brief.json")
    chg_req_p = find_file("change-requests.json")
    sources_p = find_file("sources.json")
    prov_p = find_file("provenance.json")

    if chg_req_p:
        mode = "C03_MAINTAIN_UPDATE"
    elif existing_lib_p:
        mode = "C01_AUDIT_EXISTING"
    else:
        mode = "C02_BUILD_NEW"

    # Deduplicate sources.json vs source-cards/ strictly by canonical source_id / doi / title
    raw_sources = _load_json(sources_p) if sources_p else []
    if isinstance(raw_sources, dict):
        raw_sources = raw_sources.get("sources") or raw_sources.get("items") or []
    dedup_sources: Dict[str, Dict[str, Any]] = {}
    for s in raw_sources:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("source_id") or s.get("id") or s.get("doi") or f"src_{len(dedup_sources) + 1}")
        dedup_sources[sid] = dict(s, source_id=sid, has_card=False)

    card_texts: List[Dict[str, Any]] = []
    for p in files:
        if "source-card" in str(p.relative_to(input_dir)).lower() or p.parent.name.lower() == "source-cards":
            txt = p.read_text(encoding="utf-8", errors="replace")
            sid = p.stem
            card_texts.append({"source_id": sid, "file": str(p.relative_to(input_dir)), "text": txt, "sha16": hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]})
            matched = next((k for k in dedup_sources if k.lower() == sid.lower() or sid.lower() in k.lower()), None)
            if matched:
                dedup_sources[matched]["has_card"] = True
                dedup_sources[matched]["card_file"] = str(p.relative_to(input_dir))
            else:
                dedup_sources[sid] = {"source_id": sid, "has_card": True, "card_file": str(p.relative_to(input_dir))}

    # Detect same-paper multi-entry duplicates sharing normalized DOI, title, or same_as/duplicate_of
    by_paper_key: Dict[str, List[str]] = {}
    for sid, s in dedup_sources.items():
        doi_k = _norm_key(s.get("doi"))
        title_k = _norm_key(s.get("title"))
        ptr_k = str(s.get("same_as") or s.get("duplicate_of") or "").strip()
        if doi_k:
            by_paper_key.setdefault(f"doi:{doi_k}", []).append(sid)
        if len(title_k) >= 12:
            by_paper_key.setdefault(f"title:{title_k}", []).append(sid)
        if ptr_k and ptr_k in dedup_sources:
            by_paper_key.setdefault(f"ptr:{min(sid, ptr_k)}:{max(sid, ptr_k)}", []).append(sid)
            if ptr_k not in by_paper_key[f"ptr:{min(sid, ptr_k)}:{max(sid, ptr_k)}"]:
                by_paper_key[f"ptr:{min(sid, ptr_k)}:{max(sid, ptr_k)}"].append(ptr_k)

    duplicate_paper_groups: List[Dict[str, Any]] = []
    seen_group_sets = set()
    for k, sids in by_paper_key.items():
        uniq = sorted(set(sids))
        if len(uniq) > 1:
            sig = tuple(uniq)
            if sig not in seen_group_sets:
                seen_group_sets.add(sig)
                canonical = next((x for x in uniq if dedup_sources[x].get("has_card")), uniq[0])
                aliases = [x for x in uniq if x != canonical]
                duplicate_paper_groups.append({"match_key": k, "canonical_id": canonical, "alias_ids": aliases})

    existing_lib = _load_json(existing_lib_p) if existing_lib_p else None
    existing_ev = _load_json(existing_ev_p) if existing_ev_p else None
    brief = _load_json(brief_p) if brief_p else None
    change_reqs = _load_json(chg_req_p) if chg_req_p else None

    parsed = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "mode": mode,
        "deduplicated_sources": list(dedup_sources.values()),
        "duplicate_paper_groups": duplicate_paper_groups,
        "source_cards": card_texts,
        "existing_library": existing_lib,
        "existing_evidence": existing_ev,
        "brief": brief,
        "change_requests": change_reqs,
        "provenance": _load_json(prov_p) if prov_p else None,
    }
    (out_dir / "case_parsed.json").write_text(json.dumps(parsed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Terminology Builder Digest (`case_id={parsed['case_id']}`, mode=`{mode}`)",
        f"- **Deduplicated sources**: {len(dedup_sources)} (`sources.json` & `source-cards/` merged by ID; do NOT double-count!)",
        f"- **Required 7 outputs under `/app/output/`**: `terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md`",
    ]
    if duplicate_paper_groups:
        lines.append("\n## SAME-PAPER DUPLICATE ENTRIES DETECTED (MERGE & DEDUPLICATE!)")
        for grp in duplicate_paper_groups:
            lines.append(f"- Canonical `{grp['canonical_id']}` <- merge alias entry/entries `{grp['alias_ids']}` ({grp['match_key']})")
    lines.append("\n## Deduplicated Source Registry")
    for src in list(dedup_sources.values())[:10]:
        lines.append(f"- `{src['source_id']}` (has_card={src.get('has_card')}): {str(src.get('title') or src.get('card_file') or '')[:90]}")
    if existing_lib is not None:
        items = existing_lib.get("terms") if isinstance(existing_lib, dict) else existing_lib
        lines.append(f"\n## Existing Library ({len(items or [])} rows) — Preserve Stable IDs!")
    if brief:
        lines.append(f"\n## Build Brief\n{json.dumps(brief, ensure_ascii=False)[:420]}")
    if change_reqs:
        lines.append(f"\n## Change Requests\n{json.dumps(change_reqs, ensure_ascii=False)[:420]}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `case_parsed.json`)\n"
    (out_dir / "term_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": parsed["case_id"],
        "mode": mode,
        "deduplicated_sources": len(dedup_sources),
        "duplicate_paper_groups": len(duplicate_paper_groups),
        "source_cards": len(card_texts),
        "digest_path": str(out_dir / "term_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest bilingual terminology case & deduplicate sources.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(ingest_case(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
