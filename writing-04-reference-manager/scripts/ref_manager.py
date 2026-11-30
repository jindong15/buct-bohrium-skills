#!/usr/bin/env python3
"""
ref_manager.py — Deterministic bibliography parser (BibTeX/RIS/JSON/plaintext),
explainable deduplicator, citation renumberer & body-bibliography synchronizer,
GB/T 7714-2015 / APA 7th / BibTeX formatter, and Harbor contract auditor for
Writing 04 (Reference & Citation Management).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


PREPRINT_HINTS = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "preprint")


def _norm_title(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s.lower().strip())


def _norm_doi(s: str) -> str:
    s = s.strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    return s.strip()


def _first_author_surname(authors: List[str]) -> str:
    if not authors:
        return ""
    a0 = authors[0].strip()
    if "," in a0:
        return a0.split(",")[0].strip().lower()
    parts = a0.split()
    return parts[-1].lower() if parts else a0.lower()


def _parse_bibtex(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    # Split on top-level @type{key,
    blocks = re.split(r"(?=@[A-Za-z]+\s*\{)", text)
    for blk in blocks:
        m = re.match(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,([\s\S]*)\}\s*$", blk.strip())
        if not m:
            continue
        etype, key, body = m.group(1).lower(), m.group(2).strip(), m.group(3)
        fields: Dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*(?:\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}|\"([^\"]*)\"|(\d+))", body):
            k = fm.group(1).lower()
            v = (fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else (fm.group(4) or ""))).strip()
            v = re.sub(r"\s+", " ", v.replace("{", "").replace("}", ""))
            fields[k] = v
        raw_auth = fields.get("author", "")
        authors = [a.strip() for a in re.split(r"\s+and\s+|;", raw_auth) if a.strip()]
        entries.append({
            "key": key,
            "entry_type": etype,
            "title": fields.get("title", ""),
            "authors": authors,
            "year": fields.get("year", ""),
            "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "",
            "volume": fields.get("volume", ""),
            "number": fields.get("number", ""),
            "pages": fields.get("pages", ""),
            "doi": _norm_doi(fields.get("doi", "")),
            "url": fields.get("url", ""),
            "source_file": source_file,
        })
    return entries


def _parse_ris(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    cur: Dict[str, Any] = {}
    idx = 0
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            idx += 1
            cur = {"key": f"ris_{idx:03d}", "entry_type": "article" if val == "JOUR" else ("inproceedings" if val == "CONF" else "misc"), "authors": [], "title": "", "year": "", "venue": "", "volume": "", "number": "", "pages": "", "doi": "", "url": "", "source_file": source_file}
        elif tag == "ER":
            if cur.get("title"):
                entries.append(cur)
            cur = {}
        elif cur:
            if tag in ("AU", "A1"):
                cur["authors"].append(val)
            elif tag in ("TI", "T1"):
                cur["title"] = val
            elif tag in ("PY", "Y1"):
                ym = re.search(r"\d{4}", val)
                if ym:
                    cur["year"] = ym.group(0)
            elif tag in ("JO", "JF", "T2"):
                if not cur["venue"]:
                    cur["venue"] = val
            elif tag == "VL":
                cur["volume"] = val
            elif tag == "IS":
                cur["number"] = val
            elif tag == "SP":
                cur["pages"] = val
            elif tag == "EP" and cur["pages"]:
                cur["pages"] = f"{cur['pages']}-{val}"
            elif tag == "DO":
                cur["doi"] = _norm_doi(val)
            elif tag == "UR":
                cur["url"] = val
    return entries


def _is_preprint(entry: Dict[str, Any]) -> bool:
    blob = (entry.get("venue", "") + " " + entry.get("url", "") + " " + entry.get("doi", "")).lower()
    return any(h in blob for h in PREPRINT_HINTS)


def _completeness_score(entry: Dict[str, Any]) -> int:
    score = sum(1 for k in ("title", "year", "venue", "volume", "pages", "doi") if entry.get(k))
    score += 2 if entry.get("authors") else 0
    if not _is_preprint(entry):
        score += 3  # Prefer peer-reviewed published record over preprint
    return score


def deduplicate_entries(raw_entries: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    canonical: List[Dict[str, Any]] = []
    dedup_log: List[Dict[str, Any]] = []
    non_merge: List[Dict[str, Any]] = []

    for e in raw_entries:
        e_doi = _norm_doi(e.get("doi", ""))
        e_nt = _norm_title(e.get("title", ""))
        e_fa = _first_author_surname(e.get("authors") or [])
        matched_idx: Optional[int] = None
        reason = ""

        for idx, c in enumerate(canonical):
            c_doi = _norm_doi(c.get("doi", ""))
            c_nt = _norm_title(c.get("title", ""))
            c_fa = _first_author_surname(c.get("authors") or [])

            if e_doi and c_doi and e_doi == c_doi:
                matched_idx = idx
                reason = f"Exact normalized DOI match ({e_doi})"
                break
            if e_nt and c_nt and len(e_nt) >= 16 and e_nt == c_nt:
                if (not e_fa or not c_fa or e_fa == c_fa):
                    matched_idx = idx
                    if _is_preprint(e) != _is_preprint(c):
                        reason = "Preprint-vs-published duplicate (identical normalized title + matching first author); retained published version."
                    else:
                        reason = "Exact normalized title + first author match across exports."
                    break
            # Track same first author + same year with DIFFERENT titles as explicit non-merge
            if e_fa and c_fa and e_fa == c_fa and e.get("year") and e.get("year") == c.get("year") and e_nt != c_nt:
                non_merge.append({
                    "entry_a": c["key"],
                    "entry_b": e["key"],
                    "reason": f"Same first author '{e_fa}' and year {e.get('year')} but distinct titles; kept separate.",
                })

        if matched_idx is not None:
            existing = canonical[matched_idx]
            winner, loser = (e, existing) if _completeness_score(e) > _completeness_score(existing) else (existing, e)
            # Fill missing metadata from loser without overwriting winner's better fields
            for k in ("doi", "volume", "number", "pages", "url", "venue", "year"):
                if not winner.get(k) and loser.get(k):
                    winner[k] = loser[k]
            aliases = sorted(set((existing.get("merged_keys") or []) + [existing["key"], e["key"]]) - {winner["key"]})
            winner["merged_keys"] = aliases
            canonical[matched_idx] = winner
            dedup_log.append({
                "kept_key": winner["key"],
                "merged_key": loser["key"],
                "rationale": reason,
            })
        else:
            e["merged_keys"] = []
            canonical.append(e)

    return canonical, dedup_log, non_merge


def format_entry(entry: Dict[str, Any], style: str, index: int) -> str:
    authors = entry.get("authors") or ["[Author Unreported]"]
    title = entry.get("title") or "[Title Unreported]"
    year = entry.get("year") or "n.d."
    venue = entry.get("venue") or ""
    vol = entry.get("volume") or ""
    num = entry.get("number") or ""
    pages = entry.get("pages") or ""
    doi = entry.get("doi") or ""

    if style == "gbt7714":
        auth_str = ", ".join(authors[:3]) + (", et al." if len(authors) > 3 else "")
        doc_tag = "[C]" if entry.get("entry_type") in ("inproceedings", "conference") else ("[M]" if entry.get("entry_type") == "book" else "[J]")
        vol_part = f", {vol}" + (f"({num})" if num else "") if vol else ""
        page_part = f": {pages}" if pages else ""
        doi_part = f" DOI: {doi}." if doi else ""
        venue_part = f" {venue}, {year}{vol_part}{page_part}." if venue else f" {year}."
        return f"[{index}] {auth_str}. {title}{doc_tag}.{venue_part}{doi_part}"

    if style == "apa7":
        auth_str = ", ".join(authors[:6]) + (", ... " + authors[-1] if len(authors) > 7 else "")
        vol_part = f", {vol}" + (f"({num})" if num else "") if vol else ""
        page_part = f", {pages}" if pages else ""
        doi_part = f" https://doi.org/{doi}" if doi else ""
        return f"{auth_str} ({year}). {title}. {venue}{vol_part}{page_part}.{doi_part}".strip()

    # BibTeX
    etype = entry.get("entry_type") or "article"
    lines = [f"@{etype}{{{entry['key']},"]
    lines.append(f"  author = {{{' and '.join(authors)}}},")
    lines.append(f"  title = {{{title}}},")
    if venue:
        vkey = "booktitle" if etype in ("inproceedings", "conference") else "journal"
        lines.append(f"  {vkey} = {{{venue}}},")
    if year != "n.d.":
        lines.append(f"  year = {{{year}}},")
    if vol:
        lines.append(f"  volume = {{{vol}}},")
    if num:
        lines.append(f"  number = {{{num}}},")
    if pages:
        lines.append(f"  pages = {{{pages}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    lines.append("}")
    return "\n".join(lines)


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
    return keys


def parse_and_dedup(input_dir: Path, style: str, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_entries: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in ("case.json", "task.md"):
            continue
        if p.suffix.lower() == ".bib":
            raw_entries.extend(_parse_bibtex(p.read_text(encoding="utf-8", errors="replace"), p.name))
        elif p.suffix.lower() == ".ris":
            raw_entries.extend(_parse_ris(p.read_text(encoding="utf-8", errors="replace"), p.name))
        elif p.suffix.lower() == ".json":
            data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            items = data.get("references") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            for idx, it in enumerate(items or [], start=1):
                if isinstance(it, dict) and (it.get("title") or it.get("doi")):
                    raw_entries.append({
                        "key": str(it.get("key") or it.get("id") or f"json_{idx:03d}"),
                        "entry_type": str(it.get("entry_type") or it.get("type") or "article"),
                        "title": str(it.get("title") or ""),
                        "authors": it.get("authors") if isinstance(it.get("authors"), list) else ([str(it.get("author"))] if it.get("author") else []),
                        "year": str(it.get("year") or ""),
                        "venue": str(it.get("venue") or it.get("journal") or ""),
                        "volume": str(it.get("volume") or ""),
                        "number": str(it.get("number") or it.get("issue") or ""),
                        "pages": str(it.get("pages") or ""),
                        "doi": _norm_doi(str(it.get("doi") or "")),
                        "url": str(it.get("url") or ""),
                        "source_file": p.name,
                    })

    canonical, dedup_log, non_merge = deduplicate_entries(raw_entries)
    missing_meta = []
    for e in canonical:
        miss = [f for f in ("authors", "title", "year", "venue", "doi") if not e.get(f)]
        if miss:
            missing_meta.append({"key": e["key"], "missing_fields": miss, "note": "Do NOT fabricate missing fields; flag for author verification."})

    payload = {
        "raw_count": len(raw_entries),
        "canonical_count": len(canonical),
        "dedup_merges": len(dedup_log),
        "style": style,
        "entries": canonical,
        "dedup_log": dedup_log,
        "non_merge_pairs": non_merge,
        "missing_metadata": missing_meta,
    }
    (out_dir / "library_canonical.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"raw_count": len(raw_entries), "canonical_count": len(canonical), "dedup_merges": len(dedup_log), "missing_metadata_entries": len(missing_meta)}


def sync_and_verify(
    library_path: Path,
    manuscript_path: Path,
    style: str,
    out_manuscript: Path,
    out_bib: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    report_out: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    lib = json.loads(library_path.read_text(encoding="utf-8"))
    entries = lib.get("entries") or []
    key_to_entry: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        key_to_entry[e["key"]] = e
        for mk in (e.get("merged_keys") or []):
            key_to_entry[mk] = e

    text = manuscript_path.read_text(encoding="utf-8", errors="replace")

    # Find citations in [@key1; @key2] or \cite{key1,key2} format in first-appearance order
    cite_pattern = re.compile(r"\[(@[A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*)\]|\\cite[a-z]*\{([^}]+)\}")
    order_keys: List[str] = []
    key_to_num: Dict[str, int] = {}
    orphan_keys: Set[str] = set()

    def _replace_cite(m: re.Match) -> str:
        if m.group(1):
            raw_keys = [k.strip().lstrip("@") for k in m.group(1).split(";") if k.strip()]
        else:
            raw_keys = [k.strip() for k in m.group(2).split(",") if k.strip()]

        nums: List[int] = []
        for rk in raw_keys:
            ent = key_to_entry.get(rk)
            if ent is None:
                orphan_keys.add(rk)
                continue
            ck = ent["key"]
            if ck not in key_to_num:
                order_keys.append(ck)
                key_to_num[ck] = len(order_keys)
            nums.append(key_to_num[ck])
        if not nums:
            return m.group(0)
        uniq = sorted(set(nums))
        if style == "apa7":
            parts = []
            for n in uniq:
                ent = key_to_entry[order_keys[n - 1]]
                fa = _first_author_surname(ent.get("authors") or ["Unknown"]).title()
                yr = ent.get("year") or "n.d."
                parts.append(f"{fa}, {yr}")
            return "(" + "; ".join(parts) + ")"
        # Sequential numeric compression [1,2,3] -> [1-3]
        ranges = []
        start = prev = uniq[0]
        for x in uniq[1:]:
            if x == prev + 1:
                prev = x
            else:
                ranges.append(f"{start}-{prev}" if prev >= start + 2 else (f"{start},{prev}" if prev == start + 1 else f"{start}"))
                start = prev = x
        ranges.append(f"{start}-{prev}" if prev >= start + 2 else (f"{start},{prev}" if prev == start + 1 else f"{start}"))
        return "[" + ",".join(ranges) + "]"

    synced_text = cite_pattern.sub(_replace_cite, text)
    if orphan_keys:
        errors.append(f"Orphan citation key(s) not present in canonical library: {sorted(orphan_keys)}")

    # Build synchronized bibliography strictly matching cited order
    bib_lines = [format_entry(key_to_entry[ck], style, i) for i, ck in enumerate(order_keys, start=1)]
    uncited = sorted(e["key"] for e in entries if e["key"] not in key_to_num)
    if uncited:
        warnings.append(f"{len(uncited)} library entry(ies) not cited in manuscript: {uncited[:15]}")

    out_manuscript.parent.mkdir(parents=True, exist_ok=True)
    out_manuscript.write_text(synced_text, encoding="utf-8")
    out_bib.parent.mkdir(parents=True, exist_ok=True)
    out_bib.write_text("\n".join(bib_lines) + ("\n" if bib_lines else ""), encoding="utf-8")

    # Harbor contract check
    contract_keys: Set[str] = set()
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
            res = json.loads(result_path.read_text(encoding="utf-8"))
            case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
            exp_cid = case_data.get("case_id") or case_data.get("id")
            if not res.get("case_id"):
                errors.append("result.json missing 'case_id'")
            elif exp_cid and str(res["case_id"]) != str(exp_cid):
                errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
            contract_keys = _extract_contract_keys(case_data)
            missing_c = sorted(k for k in contract_keys if k not in res)
            if missing_c:
                errors.append(f"result.json missing output_contract fields: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    rep = {
        "passed": len(errors) == 0,
        "cited_unique_count": len(order_keys),
        "orphan_keys": sorted(orphan_keys),
        "uncited_library_keys": uncited,
        "numbering_map": key_to_num,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if report_out:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        report_out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Reference deduplication, formatting, and citation sync engine.")
    parser.add_argument("--mode", required=True, choices=["parse-dedup", "sync-and-verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--library", default=None)
    parser.add_argument("--manuscript", default=None)
    parser.add_argument("--style", default="gbt7714", choices=["gbt7714", "apa7", "bibtex"])
    parser.add_argument("--out-manuscript", default=None)
    parser.add_argument("--out-bib", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--report-out", default=None)
    args = parser.parse_args()

    if args.mode == "parse-dedup":
        print(json.dumps(parse_and_dedup(Path(args.input_dir), args.style, Path(args.out_dir)), ensure_ascii=False, indent=2))
        return 0
    rep = sync_and_verify(
        Path(args.library), Path(args.manuscript), args.style,
        Path(args.out_manuscript), Path(args.out_bib),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.report_out) if args.report_out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
