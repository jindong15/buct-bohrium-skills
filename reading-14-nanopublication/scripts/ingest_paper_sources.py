#!/usr/bin/env python3
"""
ingest_paper_sources.py — Ingests scientific paper files from /input/ into a
canonical paragraph & bibliographic provenance index for Reading 14 (Nanopublication).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def _ingest_dir(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    meta: Dict[str, Any] = {
        "title": case_data.get("title"),
        "doi": case_data.get("doi"),
        "authors": case_data.get("authors") or [],
        "year": case_data.get("year"),
        "license": case_data.get("license"),
    }
    paras: List[Dict[str, Any]] = []
    has_pdf = False
    idx = 0

    def add(src_id: str, pid: Optional[str], sec: str, txt: str, page: Optional[int] = None) -> None:
        nonlocal idx
        clean = txt.strip()
        if len(clean) < 3:
            return
        idx += 1
        paras.append({
            "source_id": src_id,
            "paragraph_id": str(pid or f"p{idx:04d}"),
            "section": sec or "Body",
            "page": page,
            "verbatim_text": clean,
        })

    jsons = [p for p in files if p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "corpus-manifest.json")]
    txts = [p for p in files if p.suffix.lower() in (".md", ".txt") and p.name.lower() != "task.md"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]

    for jp in jsons:
        data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
        src_id = jp.stem
        if isinstance(data, dict):
            src_id = str(data.get("source_id") or data.get("doc_id") or src_id)
            for k in ("title", "doi", "authors", "year", "license"):
                if not meta.get(k) and data.get(k):
                    meta[k] = data[k]
            if isinstance(data.get("abstract"), str):
                add(src_id, "abstract", "Abstract", data["abstract"])
            for k in ("paragraphs", "blocks"):
                if isinstance(data.get(k), list):
                    for it in data[k]:
                        if isinstance(it, dict):
                            add(str(it.get("source_id") or src_id), it.get("paragraph_id") or it.get("id"), str(it.get("section") or "Body"), str(it.get("text") or it.get("content") or ""))
                        elif isinstance(it, str):
                            add(src_id, None, "Body", it)
            if isinstance(data.get("sections"), list):
                for s in data["sections"]:
                    if isinstance(s, dict):
                        st = str(s.get("title") or s.get("heading") or "Section")
                        for p in (s.get("paragraphs") or []):
                            if isinstance(p, dict):
                                add(src_id, p.get("paragraph_id") or p.get("id"), st, str(p.get("text") or p.get("content") or ""))
                            elif isinstance(p, str):
                                add(src_id, None, st, p)
    if not paras:
        for tp in txts:
            cur_sec = "Document"
            for blk in re.split(r"\r?\n\s*\r?\n", tp.read_text(encoding="utf-8", errors="replace")):
                c = blk.strip()
                if not c:
                    continue
                if c.startswith("#"):
                    cur_sec = c.lstrip("#").strip()
                    continue
                add(tp.stem, None, cur_sec, c)
    if not paras and pdfs:
        has_pdf = True
        if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            for pp in pdfs:
                doc = fitz.open(str(pp))
                if not doc.needs_pass:
                    for pno in range(len(doc)):
                        for b in sorted(doc[pno].get_text("blocks"), key=lambda x: (round(x[1] / 12), x[0])):
                            if len(b) >= 5 and isinstance(b[4], str):
                                add(pp.stem, f"p{pno+1:02d}_b{idx+1:04d}", "Body", re.sub(r"\s+", " ", b[4]), page=pno + 1)
                doc.close()

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "metadata": meta,
        "has_pdf_pages": has_pdf,
        "paragraph_count": len(paras),
        "paragraphs": paras,
    }
    (out_dir / "source_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [f"# Source Digest (case_id={payload['case_id']}, DOI={meta.get('doi')})", ""]
    for p in paras:
        lines.append(f"## [{p['source_id']} | {p['paragraph_id']} | {p['section']}]")
        lines.append(p["verbatim_text"])
        lines.append("")
    (out_dir / "source_digest.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return {"paragraph_count": len(paras), "has_pdf_pages": has_pdf, "doi": meta.get("doi")}


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest paper corpus for Nanopublication authoring.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(_ingest_dir(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
