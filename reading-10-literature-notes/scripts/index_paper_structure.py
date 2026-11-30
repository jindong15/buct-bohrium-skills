#!/usr/bin/env python3
"""
index_paper_structure.py — Extracts section-ordered paragraph & acronym index
from PDF, JSON, Markdown, or TXT inputs for Reading 10 (Structured Notes).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ACRONYM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{4,65}?)\s*\(([A-Z][A-Za-z0-9\-]{1,12})\)")
HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+){0,2}\.?\s+\S.+|(?:Abstract|Introduction|Background|Related Work|Methods?|Materials and Methods|Experiments?|Results?|Discussion|Conclusion(?:s)?|Limitations?|References|摘要|引言|方法|实验|结果|讨论|结论|局限性)\s*:?)$", re.IGNORECASE)


def _ingest_json(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    paras: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
    idx = 0

    def add(txt: str, sec: str, pid: Optional[str] = None) -> None:
        nonlocal idx
        clean = txt.strip()
        if len(clean) < 3:
            return
        idx += 1
        paras.append({
            "paragraph_id": str(pid or f"p{idx:04d}"),
            "section": sec or "Body",
            "page": None,
            "file": path.name,
            "verbatim_text": clean,
        })

    if isinstance(data, dict):
        for k in ("title", "doi", "authors", "year"):
            if data.get(k):
                meta[k] = data[k]
        if isinstance(data.get("abstract"), str):
            add(data["abstract"], "Abstract", "abstract")
        for key in ("paragraphs", "blocks", "chunks"):
            if isinstance(data.get(key), list):
                for item in data[key]:
                    if isinstance(item, dict):
                        add(str(item.get("text") or item.get("content") or ""), str(item.get("section") or "Body"), item.get("paragraph_id") or item.get("id"))
                    elif isinstance(item, str):
                        add(item, "Body")
        if isinstance(data.get("sections"), list):
            for s in data["sections"]:
                if not isinstance(s, dict):
                    continue
                st = str(s.get("title") or s.get("heading") or "Section")
                if isinstance(s.get("paragraphs"), list):
                    for p in s["paragraphs"]:
                        if isinstance(p, dict):
                            add(str(p.get("text") or p.get("content") or ""), st, p.get("paragraph_id") or p.get("id"))
                        elif isinstance(p, str):
                            add(p, st)
                elif isinstance(s.get("text"), str):
                    add(s["text"], st, s.get("id"))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                add(str(item.get("text") or item.get("content") or ""), str(item.get("section") or "Body"), item.get("paragraph_id") or item.get("id"))
    return paras, meta


def _ingest_text(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    paras: List[Dict[str, Any]] = []
    cur_sec = "Document"
    idx = 0
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        clean = block.strip()
        if not clean:
            continue
        if clean.startswith("#"):
            cur_sec = clean.lstrip("#").strip()
            continue
        if len(clean) <= 100 and HEADING_RE.match(clean):
            cur_sec = clean
            continue
        idx += 1
        paras.append({
            "paragraph_id": f"p{idx:04d}",
            "section": cur_sec,
            "page": None,
            "file": path.name,
            "verbatim_text": clean,
        })
    return paras


def _ingest_pdf(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    paras: List[Dict[str, Any]] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(path))
        if doc.needs_pass:
            doc.close()
            return [], [f"Encrypted PDF cannot be read: {path.name}"]
        cur_sec = "Front Matter"
        idx = 0
        for pno in range(len(doc)):
            page = doc[pno]
            blocks = sorted(page.get_text("blocks"), key=lambda b: (round(b[1] / 12), b[0]))
            for b in blocks:
                if len(b) >= 5 and isinstance(b[4], str):
                    txt = re.sub(r"\s+", " ", b[4]).strip()
                    if len(txt) < 4:
                        continue
                    if len(txt) <= 100 and HEADING_RE.match(txt):
                        cur_sec = txt
                        continue
                    idx += 1
                    paras.append({
                        "paragraph_id": f"p{pno+1:02d}_b{idx:04d}",
                        "section": cur_sec,
                        "page": pno + 1,
                        "file": path.name,
                        "verbatim_text": txt,
                    })
        doc.close()
        return paras, warnings
    warnings.append(f"No PyMuPDF backend installed to read {path.name}")
    return [], warnings


def build_index(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    paras: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
    warnings: List[str] = []
    has_pdf = False

    mat_jsons = [p for p in files if p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "corpus-manifest.json")]
    md_txts = [p for p in files if p.suffix.lower() in (".md", ".txt") and p.name.lower() != "task.md"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]

    for jp in mat_jsons:
        ps, m = _ingest_json(jp)
        if ps:
            paras.extend(ps)
            meta.update({k: v for k, v in m.items() if v})
    if not paras:
        for tp in md_txts:
            paras.extend(_ingest_text(tp))
    if not paras:
        for pp in pdfs:
            has_pdf = True
            ps, w = _ingest_pdf(pp)
            paras.extend(ps)
            warnings.extend(w)

    # Preserve observed section sequence
    section_order: List[Dict[str, Any]] = []
    sec_seen: Dict[str, int] = {}
    for p in paras:
        sec = p["section"]
        if sec not in sec_seen:
            sec_seen[sec] = len(section_order)
            section_order.append({
                "section_index": len(section_order) + 1,
                "heading": sec,
                "paragraph_ids": [p["paragraph_id"]],
            })
        else:
            section_order[sec_seen[sec]]["paragraph_ids"].append(p["paragraph_id"])

    # Harvest acronym aliases
    acronyms: Dict[str, str] = {}
    for p in paras:
        for m in ACRONYM_RE.finditer(p["verbatim_text"]):
            full, acr = re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()
            if 2 <= len(full.split()) <= 8 and acr not in acronyms:
                acronyms[acr] = full

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "metadata": meta,
        "has_pdf_pages": has_pdf,
        "section_count": len(section_order),
        "paragraph_count": len(paras),
        "acronyms": acronyms,
        "warnings": warnings,
        "sections": section_order,
        "paragraphs": paras,
    }
    (out_dir / "paper_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md_lines = [f"# Paper Structural Outline (case_id={payload['case_id']})", ""]
    for s in section_order:
        md_lines.append(f"## {s['section_index']}. {s['heading']} ({len(s['paragraph_ids'])} paragraphs)")
        for pid in s["paragraph_ids"]:
            p = next(x for x in paras if x["paragraph_id"] == pid)
            loc = f"p.{p['page']}" if p["page"] else pid
            md_lines.append(f"- **[{loc} | {pid}]** {p['verbatim_text']}")
        md_lines.append("")
    (out_dir / "paper_outline.md").write_text("\n".join(md_lines).rstrip() + "\n", encoding="utf-8")
    return {"section_count": len(section_order), "paragraph_count": len(paras), "acronyms": len(acronyms), "has_pdf_pages": has_pdf}


def main() -> int:
    parser = argparse.ArgumentParser(description="Index paper section order & paragraph anchors.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(build_index(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
