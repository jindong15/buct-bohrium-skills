#!/usr/bin/env python3
"""
index_paper_structure.py (v2) — Extracts section-ordered paragraph & acronym index
from PDF (PyMuPDF, pypdf, or Poppler pdftotext fallback), JATS/PMC XML (.xml/.nxml),
LaTeX (.tex), JSON, Markdown, or TXT inputs, plus compact <= 3 KB agent_digest.md
for Reading 10 (Structured Notes).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


ACRONYM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{4,65}?)\s*\(([A-Z][A-Za-z0-9\-]{1,12})\)")
HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+){0,2}\.?\s+\S.+|(?:Abstract|Introduction|Background|Related Work|Methods?|Materials and Methods|Experiments?|Results?|Discussion|Conclusion(?:s)?|Limitations?|References|摘要|引言|方法|实验|结果|讨论|结论|局限性)\s*:?)$",
    re.IGNORECASE,
)
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*[A-Za-z]?\d+|Table\s*[A-Za-z]?\d+|Eq(?:uation)?\.?\s*\(?\d+\)?)|(?:图|表)\s*\d+", re.IGNORECASE)


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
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
    return sorted(keys)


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


def _ingest_jats_xml(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Parse JATS / PMC XML articles cleanly with stdlib ElementTree."""
    paras: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
    idx = 0

    def local_tag(tag: str) -> str:
        return tag.split("}")[-1].lower()

    def iter_text(el: ET.Element) -> str:
        return re.sub(r"\s+", " ", "".join(el.itertext())).strip()

    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return [], {}

    for el in root.iter():
        t = local_tag(el.tag)
        if t == "article-title" and "title" not in meta:
            meta["title"] = iter_text(el)
        elif t == "abstract":
            for child in el.iter():
                if local_tag(child.tag) == "p":
                    txt = iter_text(child)
                    if len(txt) >= 3:
                        idx += 1
                        paras.append({"paragraph_id": str(child.attrib.get("id") or f"abs_{idx:03d}"), "section": "Abstract", "page": None, "file": path.name, "verbatim_text": txt})

    def walk_sec(el: ET.Element, parent_sec: str) -> None:
        nonlocal idx
        cur_sec = parent_sec
        for ch in el:
            lt = local_tag(ch.tag)
            if lt == "title":
                t_txt = iter_text(ch)
                if t_txt:
                    cur_sec = t_txt
            elif lt == "p":
                txt = iter_text(ch)
                if len(txt) >= 3:
                    idx += 1
                    paras.append({"paragraph_id": str(ch.attrib.get("id") or f"p{idx:04d}"), "section": cur_sec, "page": None, "file": path.name, "verbatim_text": txt})
            elif lt == "sec":
                sub_title = next((iter_text(x) for x in ch if local_tag(x.tag) == "title"), cur_sec)
                walk_sec(ch, sub_title or cur_sec)

    body = next((el for el in root.iter() if local_tag(el.tag) == "body"), None)
    if body is not None:
        walk_sec(body, "Body")
    return paras, meta


def _ingest_tex(path: Path) -> List[Dict[str, Any]]:
    raw = "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in path.read_text(encoding="utf-8", errors="replace").splitlines())
    paras: List[Dict[str, Any]] = []
    cur_sec = "Document"
    idx = 0
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        clean = block.strip()
        if not clean:
            continue
        sm = re.match(r"\\(?:sub)*section\*?\{([^}]+)\}", clean)
        if sm:
            cur_sec = sm.group(1).strip()
            rest = clean[sm.end():].strip()
            if not rest:
                continue
            clean = rest
        elif "\\begin{abstract}" in clean:
            cur_sec = "Abstract"
            clean = re.sub(r"\\(?:begin|end)\{abstract\}", "", clean).strip()
        if len(clean) < 3 or clean.startswith("\\documentclass") or clean.startswith("\\usepackage"):
            continue
        idx += 1
        paras.append({"paragraph_id": f"p{idx:04d}", "section": cur_sec, "page": None, "file": path.name, "verbatim_text": clean})
    return paras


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

    if importlib.util.find_spec("pypdf") is not None:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            return [], [f"Encrypted PDF cannot be read: {path.name}"]
        cur_sec = "Front Matter"
        idx = 0
        for pno, page in enumerate(reader.pages):
            for blk in re.split(r"\r?\n\s*\r?\n", page.extract_text() or ""):
                txt = re.sub(r"\s+", " ", blk).strip()
                if len(txt) < 4:
                    continue
                if len(txt) <= 100 and HEADING_RE.match(txt):
                    cur_sec = txt
                    continue
                idx += 1
                paras.append({"paragraph_id": f"p{pno+1:02d}_b{idx:04d}", "section": cur_sec, "page": pno + 1, "file": path.name, "verbatim_text": txt})
        return paras, warnings

    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, str(path), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            cur_sec = "Front Matter"
            idx = 0
            pages = proc.stdout.split("\f")
            for pno, ptxt in enumerate(pages):
                for blk in re.split(r"\r?\n\s*\r?\n", ptxt):
                    txt = re.sub(r"\s+", " ", blk).strip()
                    if len(txt) < 4:
                        continue
                    if len(txt) <= 100 and HEADING_RE.match(txt):
                        cur_sec = txt
                        continue
                    idx += 1
                    paras.append({"paragraph_id": f"p{pno+1:02d}_b{idx:04d}", "section": cur_sec, "page": pno + 1, "file": path.name, "verbatim_text": txt})
            return paras, warnings

    warnings.append(f"No PyMuPDF/pypdf/pdftotext backend available to read {path.name}")
    return [], warnings


def build_index(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = _extract_contract_keys(case_data)

    paras: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
    warnings: List[str] = []
    has_pdf = False

    mat_jsons = [p for p in files if p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "corpus-manifest.json")]
    xmls = [p for p in files if p.suffix.lower() in (".xml", ".nxml")]
    texs = [p for p in files if p.suffix.lower() == ".tex"]
    md_txts = [p for p in files if p.suffix.lower() in (".md", ".txt") and p.name.lower() != "task.md"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]

    for jp in mat_jsons:
        ps, m = _ingest_json(jp)
        if ps:
            paras.extend(ps)
            meta.update({k: v for k, v in m.items() if v})
    if not paras:
        for xp in xmls:
            ps, m = _ingest_jats_xml(xp)
            if ps:
                paras.extend(ps)
                meta.update({k: v for k, v in m.items() if v})
    if not paras:
        for tx in texs:
            paras.extend(_ingest_tex(tx))
    if not paras:
        for tp in md_txts:
            paras.extend(_ingest_text(tp))
    if not paras:
        for pp in pdfs:
            has_pdf = True
            ps, w = _ingest_pdf(pp)
            paras.extend(ps)
            warnings.extend(w)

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

    acronyms: Dict[str, str] = {}
    fig_tabs: Set[str] = set()
    total_chars = 0
    for p in paras:
        vt = p["verbatim_text"]
        total_chars += len(vt)
        for m in ACRONYM_RE.finditer(vt):
            full, acr = re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()
            if 2 <= len(full.split()) <= 8 and acr not in acronyms:
                acronyms[acr] = full
        for fm in FIG_TAB_RE.finditer(vt):
            fig_tabs.add(re.sub(r"\s+", " ", fm.group(0)).strip())

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "metadata": meta,
        "has_pdf_pages": has_pdf,
        "section_count": len(section_order),
        "paragraph_count": len(paras),
        "acronyms": acronyms,
        "figure_table_mentions": sorted(fig_tabs)[:30],
        "warnings": warnings,
        "sections": section_order,
        "paragraphs": paras,
    }
    (out_dir / "paper_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Bounded paper_outline.md (truncate paragraph previews when full doc > 24 KB)
    truncate_preview = total_chars > 24000
    para_by_id = {p["paragraph_id"]: p for p in paras}
    md_lines = [f"# Paper Structural Outline (case_id={payload['case_id']})", ""]
    for s in section_order:
        md_lines.append(f"## {s['section_index']}. {s['heading']} ({len(s['paragraph_ids'])} paragraphs)")
        for pid in s["paragraph_ids"]:
            p = para_by_id[pid]
            loc = f"p.{p['page']}" if p["page"] else pid
            txt = (p["verbatim_text"][:317] + "...") if (truncate_preview and len(p["verbatim_text"]) > 320) else p["verbatim_text"]
            md_lines.append(f"- **[{loc} | {pid}]** {txt}")
        md_lines.append("")
    (out_dir / "paper_outline.md").write_text("\n".join(md_lines).rstrip() + "\n", encoding="utf-8")

    # Compact <= 3 KB agent_digest.md
    digest_lines = [
        f"# Literature Notes Compact Digest (case_id: {payload['case_id']})",
        f"- Output contract keys: `{contract_keys}`",
        f"- Has PDF pages: `{has_pdf}` | Sections: {len(section_order)} | Paragraphs: {len(paras)} | Chars: {total_chars}",
        f"- Acronyms: `{acronyms}`",
        f"- Figure/Table mentions: `{sorted(fig_tabs)[:20]}`",
        "\n## Section Skeleton",
    ]
    for s in section_order:
        digest_lines.append(f"{s['section_index']}. **{s['heading']}** ({len(s['paragraph_ids'])} paras: `{s['paragraph_ids'][:6]}`)")
    if warnings:
        digest_lines.append(f"\n## Warnings\n- {warnings}")
    d_txt = "\n".join(digest_lines) + "\n"
    if len(d_txt.encode("utf-8")) > 3000:
        d_txt = d_txt[:2950] + "\n...[truncated]\n"
    (out_dir / "agent_digest.md").write_text(d_txt, encoding="utf-8")

    return {
        "section_count": len(section_order),
        "paragraph_count": len(paras),
        "acronyms": len(acronyms),
        "has_pdf_pages": has_pdf,
        "digest_path": str(out_dir / "agent_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Index paper section order & paragraph anchors (v2).")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(build_index(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
