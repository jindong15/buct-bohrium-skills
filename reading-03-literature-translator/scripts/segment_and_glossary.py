#!/usr/bin/env python3
"""
segment_and_glossary.py — Multi-format scientific document segmenter, protected-token
extractor, and terminology/acronym harvester for Reading 03 (Literature Translation).

Reads PDF, JSON, Markdown, or plain text from /input/, produces:
  - segments.json: ordered paragraph units with stable para_id, section, location,
    source_text, and extracted protected tokens (numbers, citations, Fig/Table refs, formulas).
  - glossary_draft.json: frequency-ranked candidate terms & acronym definitions
    ("Full Name (ACR)") ready to lock before translation.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ACRONYM_DEF_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{4,65}?)\s*\(([A-Z][A-Za-z0-9\-]{1,12})\)")
NUMBER_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?:\s*[±×x]\s*\d+(?:\.\d+)?)?(?:\s*(?:%|°C|K|nm|μm|mm|cm|mL|mg|kg|mol|mM|μM|nM|eV|bar|Pa|MPa|GPa|Hz|kHz|MHz|GHz|ms|s|min|h|days?|years?))?(?![A-Za-z0-9_])")
CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?)*\)")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq(?:uation)?\.?|Scheme|Section|Sec\.?|图|表|式)\s*[A-Za-z]?\d+(?:[.\-]\d+)?[A-Za-z]?", re.IGNORECASE)
NEGATION_HEDGE_RE = re.compile(r"\b(?:not|never|no\s+significant|neither|nor|cannot|without|fail(?:s|ed)?\s+to|unlikely|may|might|could|suggest(?:s|ed)?|indicate(?:s|ed)?|appear(?:s|ed)?\s+to|potentially|approximately|roughly|however|although|whereas|despite)\b", re.IGNORECASE)


def _extract_protected(text: str) -> Dict[str, List[str]]:
    nums = sorted(set(m.group(0).strip() for m in NUMBER_UNIT_RE.finditer(text) if len(m.group(0).strip()) > 0))
    cites = sorted(set(m.group(0).strip() for m in CITATION_RE.finditer(text)))
    refs = sorted(set(m.group(0).strip() for m in FIG_TAB_RE.finditer(text)))
    hedges = sorted(set(m.group(0).strip().lower() for m in NEGATION_HEDGE_RE.finditer(text)))
    return {
        "numbers_and_units": nums[:60],
        "citations": cites[:40],
        "figure_table_eq_refs": refs[:40],
        "negation_and_hedge_cues": hedges[:30],
    }


def _read_pdf_segments(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    segs: List[Dict[str, Any]] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        if doc.needs_pass:
            doc.close()
            return [], [f"Encrypted PDF cannot be read without password: {pdf_path.name}"]
        idx = 0
        for pno in range(len(doc)):
            page = doc[pno]
            blocks = sorted(page.get_text("blocks"), key=lambda b: (round(b[1] / 12), b[0]))
            page_chars = 0
            for b in blocks:
                if len(b) >= 5 and isinstance(b[4], str):
                    txt = re.sub(r"\s+", " ", b[4]).strip()
                    if len(txt) < 4:
                        continue
                    page_chars += len(txt)
                    idx += 1
                    segs.append({
                        "para_id": f"P{idx:04d}",
                        "section": "body",
                        "location": {"file": pdf_path.name, "page": pno + 1, "bbox": [round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)]},
                        "source_text": txt,
                        "protected": _extract_protected(txt),
                    })
            if page_chars < 30:
                warnings.append(f"Page {pno + 1} of {pdf_path.name} has very low text density ({page_chars} chars); likely scanned/image-only.")
        doc.close()
        return segs, warnings

    if importlib.util.find_spec("pypdf") is not None:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(pdf_path))
        idx = 0
        for pno, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            for chunk in re.split(r"\n\s*\n", raw):
                txt = re.sub(r"\s+", " ", chunk).strip()
                if len(txt) < 4:
                    continue
                idx += 1
                segs.append({
                    "para_id": f"P{idx:04d}",
                    "section": "body",
                    "location": {"file": pdf_path.name, "page": pno},
                    "source_text": txt,
                    "protected": _extract_protected(txt),
                })
        return segs, warnings

    warnings.append(f"No PDF backend (pymupdf/pypdf) available to parse {pdf_path.name}.")
    return [], warnings


def _read_json_segments(json_path: Path) -> List[Dict[str, Any]]:
    data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
    segs: List[Dict[str, Any]] = []
    idx = 0

    def add(txt: str, sec: str, pid: Optional[str] = None) -> None:
        nonlocal idx
        clean = txt.strip()
        if len(clean) < 3:
            return
        idx += 1
        segs.append({
            "para_id": str(pid or f"P{idx:04d}"),
            "section": sec,
            "location": {"file": json_path.name, "paragraph_id": str(pid or f"P{idx:04d}")},
            "source_text": clean,
            "protected": _extract_protected(clean),
        })

    if isinstance(data, dict):
        if isinstance(data.get("title"), str):
            add(data["title"], "Title", "title")
        if isinstance(data.get("abstract"), str):
            add(data["abstract"], "Abstract", "abstract")
        for key in ("paragraphs", "segments", "blocks"):
            if isinstance(data.get(key), list):
                for item in data[key]:
                    if isinstance(item, str):
                        add(item, "body")
                    elif isinstance(item, dict):
                        t = item.get("text") or item.get("source_text") or item.get("content") or ""
                        add(str(t), str(item.get("section") or "body"), item.get("paragraph_id") or item.get("para_id") or item.get("id"))
        if isinstance(data.get("sections"), list):
            for s in data["sections"]:
                if not isinstance(s, dict):
                    continue
                stitle = str(s.get("title") or s.get("heading") or "section")
                if isinstance(s.get("paragraphs"), list):
                    for p in s["paragraphs"]:
                        if isinstance(p, str):
                            add(p, stitle)
                        elif isinstance(p, dict):
                            add(str(p.get("text") or p.get("content") or ""), stitle, p.get("paragraph_id") or p.get("id"))
                elif isinstance(s.get("text"), str):
                    add(s["text"], stitle, s.get("id"))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                add(item, "body")
            elif isinstance(item, dict):
                add(str(item.get("text") or item.get("source_text") or ""), str(item.get("section") or "body"), item.get("paragraph_id") or item.get("id"))
    return segs


def _read_text_segments(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    segs: List[Dict[str, Any]] = []
    cur_sec = "Document"
    idx = 0
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        clean = block.strip()
        if not clean:
            continue
        if clean.startswith("#"):
            cur_sec = clean.lstrip("#").strip()
        idx += 1
        segs.append({
            "para_id": f"P{idx:04d}",
            "section": cur_sec,
            "location": {"file": path.name, "paragraph_index": idx},
            "source_text": clean,
            "protected": _extract_protected(clean),
        })
    return segs


def harvest_glossary(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    acr_defs: Dict[str, Dict[str, Any]] = {}
    cap_phrases: Counter = Counter()
    all_text = "\n".join(s["source_text"] for s in segments)

    for s in segments:
        txt = s["source_text"]
        for m in ACRONYM_DEF_RE.finditer(txt):
            full_term = re.sub(r"\s+", " ", m.group(1)).strip(" ,;:-")
            acr = m.group(2).strip()
            # Keep only plausible multi-word scientific terms
            words = full_term.split()
            if len(words) < 2 or len(words) > 8:
                continue
            if acr not in acr_defs:
                occ = len(re.findall(rf"\b{re.escape(acr)}\b", all_text))
                acr_defs[acr] = {
                    "source_term": full_term,
                    "acronym": acr,
                    "first_seen_para": s["para_id"],
                    "frequency": occ,
                    "target_term": "",
                    "do_not_translate": False,
                    "notes": "Lock canonical translation before translating body.",
                }
        # Also harvest recurring technical hyphenated or capitalized multi-word terms
        for m in re.finditer(r"\b[A-Za-z]+-[A-Za-z][A-Za-z0-9\-]{2,}\b", txt):
            tok = m.group(0)
            if not tok[0].isdigit():
                cap_phrases[tok.lower()] += 1

    entries = sorted(acr_defs.values(), key=lambda x: (-x["frequency"], x["acronym"]))
    seen_terms = {e["source_term"].lower() for e in entries}
    for term, freq in cap_phrases.most_common(25):
        if freq >= 2 and term not in seen_terms:
            entries.append({
                "source_term": term,
                "acronym": None,
                "first_seen_para": None,
                "frequency": freq,
                "target_term": "",
                "do_not_translate": False,
                "notes": "Recurring compound term; keep uniform translation.",
            })
    return entries


def run_segment(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    segments: List[Dict[str, Any]] = []
    warnings: List[str] = []
    source_files: List[str] = []

    # Priority: explicit material JSON -> markdown/txt -> PDF
    material_jsons = [p for p in files if p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "corpus-manifest.json", "glossary.json")]
    md_txts = [p for p in files if p.suffix.lower() in (".md", ".txt") and p.name.lower() != "task.md"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]

    for jp in material_jsons:
        s = _read_json_segments(jp)
        if s:
            segments.extend(s)
            source_files.append(str(jp.relative_to(input_dir)))
    if not segments:
        for tp in md_txts:
            s = _read_text_segments(tp)
            if s:
                segments.extend(s)
                source_files.append(str(tp.relative_to(input_dir)))
    if not segments:
        for pp in pdfs:
            s, w = _read_pdf_segments(pp)
            segments.extend(s)
            warnings.extend(w)
            source_files.append(str(pp.relative_to(input_dir)))

    glossary_draft = harvest_glossary(segments)
    seg_payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "source_files": source_files,
        "segment_count": len(segments),
        "warnings": warnings,
        "segments": segments,
    }
    gloss_payload = {
        "case_id": seg_payload["case_id"],
        "entry_count": len(glossary_draft),
        "entries": glossary_draft,
    }

    (out_dir / "segments.json").write_text(json.dumps(seg_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "glossary_draft.json").write_text(json.dumps(gloss_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"segment_count": len(segments), "glossary_candidates": len(glossary_draft), "source_files": source_files, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment scientific paper and harvest candidate glossary.")
    parser.add_argument("--input-dir", required=True, help="Input directory (/input)")
    parser.add_argument("--out-dir", required=True, help="Work output directory")
    args = parser.parse_args()
    summary = run_segment(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
