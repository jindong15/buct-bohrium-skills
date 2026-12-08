#!/usr/bin/env python3
"""
intro_evidence_auditor.py (v2) — Evidence-bank indexer (.bib/.json/.ris/.md/.txt),
quantitative artifact/figure scanner, compact evidence_digest.md emitter, and
deterministic citation, taxonomy-grouping, gap-derivation, chronological-list,
and contribution-alignment auditor for Writing 08 (Introduction & Related Work).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


CITE_KEY_RE = re.compile(r"\[@([A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*)\]|\\cite[a-z]*\{([^}]+)\}")
CLICHE_RE = re.compile(
    r"\b(?:in\s+recent\s+years,?\s+[^.]{0,50}(?:widespread\s+attention|rapid\s+development|attracted\s+great\s+interest)|with\s+the\s+rapid\s+development\s+of)\b"
    r"|近年来.{0,20}(?:受到广泛关注|发展迅速)",
    re.IGNORECASE,
)
YEAR_LED_SENT_RE = re.compile(r"^(?:in\s+(?:19|20)\d{2}\b|(?:19|20)\d{2}\s*年)", re.IGNORECASE)
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*[A-Za-z]?\d+|Table\s*[A-Za-z]?\d+|Eq(?:uation)?\.?\s*\(?\d+\)?)|(?:图|表)\s*\d+", re.IGNORECASE)
QUANT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|nm|ms|min|h|kg|mg|μg|ml|mW|W|V|K|°C)\b", re.IGNORECASE)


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
        if isinstance(oc.get("fields"), list):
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


def _parse_ris_items(raw: str, rel: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    cur: Dict[str, Any] = {}
    for ln in raw.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", ln.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"authors": [], "source_file": rel}
        elif tag == "ER":
            if cur:
                key = str(cur.get("id") or "").strip()
                if not key:
                    fa = re.sub(r"[^a-z0-9]", "", (cur["authors"][0].split(",")[0].split()[-1] if cur["authors"] else "ref").lower())
                    yr = re.search(r"\d{4}", str(cur.get("year") or ""))
                    key = f"{fa}{yr.group(0) if yr else 'nd'}"
                cur["key"] = key
                items.append(cur)
                cur = {}
        elif cur is not None:
            if tag == "ID":
                cur["id"] = val
            elif tag in ("AU", "A1"):
                cur.setdefault("authors", []).append(val)
            elif tag in ("TI", "T1"):
                cur["title"] = val
            elif tag in ("PY", "Y1"):
                cur["year"] = val[:4]
    return items


def _write_evidence_digest(bank: Dict[str, Any], digest_path: Path) -> None:
    lines = [
        f"# Intro & Related Work Evidence Digest (case_id: {bank.get('case_id')})",
        f"- Source files: `{bank.get('source_files')}`",
        f"- Output contract keys: `{bank.get('contract_keys_hint')}`",
        f"- Available citation keys ({bank.get('literature_count')}): `{bank.get('available_citation_keys')}`",
        f"- Indexed figures/tables: `{bank.get('indexed_artifacts')}`",
        f"- Quantitative values in input: `{bank.get('indexed_numbers')}`",
        "\n## Literature Items",
    ]
    for it in (bank.get("literature_items") or [])[:25]:
        lines.append(f"- `{it.get('key')}` ({it.get('year') or 'n.d.'}) — {str(it.get('title') or '')[:90]} [{it.get('source_file')}]")
    text = "\n".join(lines) + "\n"
    if len(text.encode("utf-8")) > 3000:
        text = text[:2950] + "\n...[truncated]\n"
    digest_path.parent.mkdir(parents=True, exist_ok=True)
    digest_path.write_text(text, encoding="utf-8")


def run_index(input_dir: Path, out_path: Path, digest_out: Optional[Path] = None) -> Dict[str, Any]:
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    citation_keys: Set[str] = set()
    literature_items: List[Dict[str, Any]] = []
    source_files: List[str] = []
    artifacts: Set[str] = set()
    quant_nums: Set[str] = set()

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        raw = p.read_text(encoding="utf-8", errors="replace")
        for m in FIG_TAB_RE.finditer(raw):
            artifacts.add(re.sub(r"\s+", " ", m.group(0)).strip())
        for m in QUANT_RE.finditer(raw):
            quant_nums.add(re.sub(r"\s+", " ", m.group(0)).strip())

        suf = p.suffix.lower()
        if suf == ".bib":
            for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", raw):
                if m.group(1).lower() in ("string", "preamble", "comment"):
                    continue
                k = m.group(2).strip()
                citation_keys.add(k)
                literature_items.append({"key": k, "source_file": rel})
        elif suf == ".ris":
            for it in _parse_ris_items(raw, rel):
                citation_keys.add(it["key"])
                literature_items.append({"key": it["key"], "title": it.get("title"), "year": it.get("year"), "source_file": rel})
        elif suf == ".json":
            try:
                data = json.loads(raw)
            except Exception:
                continue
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
        elif suf in (".md", ".txt"):
            for m in CITE_KEY_RE.finditer(raw):
                if m.group(1):
                    for part in m.group(1).split(";"):
                        k = part.strip().lstrip("@")
                        if k:
                            citation_keys.add(k)
                elif m.group(2):
                    for part in m.group(2).split(","):
                        k = part.strip()
                        if k:
                            citation_keys.add(k)
            for ln in raw.splitlines():
                rm = re.match(r"^\s*\[(\d+)\]\s+(.{10,200})$", ln)
                if rm:
                    num_key = f"ref_{rm.group(1)}"
                    citation_keys.add(num_key)
                    yr_m = re.search(r"\b((?:19|20)\d{2})\b", rm.group(2))
                    literature_items.append({"key": num_key, "title": rm.group(2)[:100], "year": yr_m.group(1) if yr_m else None, "source_file": rel})

    digest_path = digest_out or (out_path.parent / "evidence_digest.md")
    bank = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "source_files": source_files,
        "available_citation_keys": sorted(citation_keys),
        "literature_count": len(citation_keys),
        "literature_items": literature_items,
        "indexed_artifacts": sorted(artifacts)[:30],
        "indexed_numbers": sorted(quant_nums)[:30],
        "evidence_digest_path": str(digest_path),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bank, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_evidence_digest(bank, digest_path)
    return {
        "source_files": len(source_files),
        "available_citation_keys": len(citation_keys),
        "indexed_artifacts": len(artifacts),
        "digest_path": str(digest_path),
    }


def run_verify(
    bank_path: Path,
    bundle_path: Optional[Path],
    manuscript_path: Optional[Path],
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    bnd: Dict[str, Any] = json.loads(bundle_path.read_text(encoding="utf-8")) if (bundle_path and bundle_path.is_file()) else {}
    res: Dict[str, Any] = json.loads(result_path.read_text(encoding="utf-8")) if (result_path and result_path.is_file()) else {}
    valid_keys = set(bank.get("available_citation_keys") or [])

    if manuscript_path and manuscript_path.is_file():
        text = manuscript_path.read_text(encoding="utf-8", errors="replace").strip()
    else:
        text = str(bnd.get("manuscript_text") or res.get("manuscript_text") or "").strip()
    if len(text) < 100:
        errors.append("manuscript text is missing or too short (<100 chars)")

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

    if CLICHE_RE.search(text[:500]):
        warnings.append("Opening contains generic filler phrasing ('In recent years... widespread attention'); tighten to concrete technical problem.")

    # Chronological laundry-list check (>= 3 consecutive year-led sentences)
    sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", text) if s.strip()]
    run_len = 0
    max_run = 0
    for s in sents:
        if YEAR_LED_SENT_RE.match(s):
            run_len += 1
            max_run = max(max_run, run_len)
        else:
            run_len = 0
    if max_run >= 3:
        warnings.append(f"Detected {max_run} consecutive year-led sentences; reorganize Related Work into thematic taxonomy groups instead of chronological listing.")

    tax = bnd.get("related_work_taxonomy") if bnd.get("related_work_taxonomy") is not None else (res.get("related_work_taxonomy") or [])
    if not isinstance(tax, list) or len(tax) < 2:
        errors.append("related_work_taxonomy must group literature into at least 2 thematic routes/dimensions (not a chronological list).")
    else:
        for i, grp in enumerate(tax):
            if not grp.get("group_name") or not grp.get("shared_limitations"):
                errors.append(f"related_work_taxonomy[{i}] missing 'group_name' or 'shared_limitations'")
            for ck in (grp.get("cited_keys") or []):
                if valid_keys and ck not in valid_keys:
                    errors.append(f"related_work_taxonomy[{i}] references unknown citation key '{ck}'")

    gap = bnd.get("gap_derivation") if bnd.get("gap_derivation") is not None else res.get("gap_derivation")
    if not isinstance(gap, dict) or not gap.get("gap_statement") or not gap.get("derived_from_keys"):
        errors.append("gap_derivation must state 'gap_statement' and 'derived_from_keys' linking back to cited limitations.")
    elif valid_keys:
        bad_gap_keys = [k for k in gap.get("derived_from_keys", []) if k not in valid_keys]
        if bad_gap_keys:
            errors.append(f"gap_derivation cites unknown keys: {bad_gap_keys}")

    contribs = bnd.get("contributions_map") if bnd.get("contributions_map") is not None else (res.get("contributions_map") or [])
    if not isinstance(contribs, list) or not contribs:
        errors.append("Missing non-empty 'contributions_map' mapping each contribution 1-to-1 to input methods/results/figures.")
    else:
        for i, c in enumerate(contribs):
            if not c.get("contribution") or not c.get("evidence_source"):
                errors.append(f"contributions_map[{i}] missing 'contribution' or 'evidence_source'")
            if c.get("verified_in_input") is False:
                warnings.append(f"contributions_map[{i}] flagged unverified in input; ensure it is marked as author-confirmation item.")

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
    parser = argparse.ArgumentParser(description="Index corpus & audit Introduction / Related Work drafts (v2).")
    parser.add_argument("--mode", required=True, choices=["index", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--digest-out", default=None)
    parser.add_argument("--evidence-bank", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--manuscript", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "index":
        print(json.dumps(run_index(Path(args.input_dir), Path(args.out), Path(args.digest_out) if args.digest_out else None), ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.evidence_bank),
        Path(args.bundle) if args.bundle else None,
        Path(args.manuscript) if args.manuscript else None,
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
