#!/usr/bin/env python3
"""
ingest_corpus.py — Deterministic multi-paper corpus & JATS XML ingestion for
Reading 15 (Literature Knowledge Graph Construction).

Strictly handles the Harbor multi-paper input contract:
  - Reads corpus-manifest.json (distinct DOI, title, authors, source_hash, license per paper)
    and NEVER leaks Paper 1 root metadata onto Paper 2.
  - Ingests primary-material.json, secondary-material.json, and material.json into a
    canonical paragraph index keyed by (source_id, paragraph_id).
  - Parses secondary-publisher.xml (and any other *.xml JATS files) to extract original
    <inline-formula>, <disp-formula>, <sub>, <sup>, and <p id="..."> elements so
    linearized inline math/subscripts/superscripts can be audited accurately.
  - Explicitly records location_scheme="jats_paragraph_id", has_pdf_pages=False,
    and input boundary flags (no image pixels, no supplementary files, no raw tables)
    to make fabricated page numbers or inferred data structurally impossible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8", errors="replace"))


def _extract_paragraphs_from_material(data: Any, default_source_id: str, file_name: str) -> List[Dict[str, Any]]:
    """
    Flexibly parse paragraph records from primary-material.json, secondary-material.json,
    or material.json across common Harbor JSON shapes:
      - {"paragraphs": [{"paragraph_id": ..., "text": ..., "section": ..., "source_id": ...}]}
      - {"sections": [{"title": ..., "paragraphs": [...]}]}
      - {"documents": [{"source_id": ..., "paragraphs": [...]}]}
      - [{"paragraph_id": ..., "text": ..., ...}]
    """
    records: List[Dict[str, Any]] = []

    def add_para(p_obj: Any, src_id: str, section: str, fallback_idx: int) -> None:
        if isinstance(p_obj, str):
            txt = p_obj.strip()
            if not txt:
                return
            records.append({
                "source_id": src_id,
                "paragraph_id": f"{src_id}_p{fallback_idx:04d}",
                "section": section,
                "verbatim_text": txt,
                "source_file": file_name,
            })
            return
        if not isinstance(p_obj, dict):
            return
        pid = (
            p_obj.get("paragraph_id")
            or p_obj.get("para_id")
            or p_obj.get("jats_id")
            or p_obj.get("id")
            or f"{src_id}_p{fallback_idx:04d}"
        )
        txt = (
            p_obj.get("text")
            or p_obj.get("verbatim_text")
            or p_obj.get("content")
            or p_obj.get("body")
            or ""
        )
        if not isinstance(txt, str) or not txt.strip():
            return
        p_src = str(p_obj.get("source_id") or p_obj.get("doc_id") or p_obj.get("paper_id") or src_id)
        p_sec = str(p_obj.get("section") or p_obj.get("section_title") or p_obj.get("heading") or section or "body")
        records.append({
            "source_id": p_src,
            "paragraph_id": str(pid),
            "section": p_sec,
            "verbatim_text": txt.strip(),
            "source_file": file_name,
        })

    if isinstance(data, list):
        for i, item in enumerate(data, start=1):
            add_para(item, default_source_id, "body", i)
        return records

    if not isinstance(data, dict):
        return records

    doc_src = str(data.get("source_id") or data.get("doc_id") or data.get("paper_id") or default_source_id)

    # 1. Nested documents array
    if isinstance(data.get("documents"), list):
        for d_idx, doc in enumerate(data["documents"], start=1):
            if isinstance(doc, dict):
                sub_src = str(doc.get("source_id") or doc.get("doc_id") or doc.get("id") or f"doc_{d_idx}")
                records.extend(_extract_paragraphs_from_material(doc, sub_src, file_name))

    # 2. Direct paragraphs list
    for key in ("paragraphs", "blocks", "chunks", "items", "entries"):
        if isinstance(data.get(key), list):
            for i, item in enumerate(data[key], start=1):
                add_para(item, doc_src, "body", i)

    # 3. Sections list containing paragraphs
    if isinstance(data.get("sections"), list):
        counter = len(records)
        for s_idx, sec in enumerate(data["sections"], start=1):
            if not isinstance(sec, dict):
                continue
            s_title = str(sec.get("title") or sec.get("heading") or sec.get("section") or f"section_{s_idx}")
            if isinstance(sec.get("paragraphs"), list):
                for p in sec["paragraphs"]:
                    counter += 1
                    add_para(p, doc_src, s_title, counter)
            elif isinstance(sec.get("text"), str) and sec["text"].strip():
                counter += 1
                add_para({"paragraph_id": sec.get("id") or sec.get("paragraph_id"), "text": sec["text"]}, doc_src, s_title, counter)

    # 4. Abstract as standalone string/dict if not already in paragraphs
    abstract = data.get("abstract")
    if isinstance(abstract, str) and abstract.strip():
        if not any(r["paragraph_id"] == "abstract" and r["source_id"] == doc_src for r in records):
            records.insert(0, {
                "source_id": doc_src,
                "paragraph_id": "abstract",
                "section": "Abstract",
                "verbatim_text": abstract.strip(),
                "source_file": file_name,
            })

    return records


def _parse_jats_xml_formulas(xml_path: Path) -> Dict[str, Any]:
    """
    Parse JATS XML (e.g. secondary-publisher.xml) to extract exact <p id="...">
    elements containing <inline-formula>, <disp-formula>, <sub>, <sup>, or <tex-math>,
    preserving structural formatting that may have been linearized in JSON.
    """
    try:
        tree = ET.parse(str(xml_path))
        root = tree.getroot()
    except Exception as exc:
        return {"file": xml_path.name, "parsed": False, "error": str(exc), "formulas": [], "xml_paragraphs": {}}

    formulas: List[Dict[str, Any]] = []
    xml_paragraphs: Dict[str, str] = {}

    def render_structured_text(el: ET.Element) -> str:
        tag = _strip_ns(el.tag)
        inner = (el.text or "")
        for child in el:
            c_tag = _strip_ns(child.tag)
            c_txt = render_structured_text(child)
            if c_tag == "sub":
                inner += f"_{{{c_txt}}}"
            elif c_tag == "sup":
                inner += f"^{{{c_txt}}}"
            elif c_tag in ("inline-formula", "disp-formula"):
                # Prefer tex-math if present
                tex = None
                for desc in child.iter():
                    if _strip_ns(desc.tag) == "tex-math" and (desc.text or "").strip():
                        tex = (desc.text or "").strip()
                        break
                inner += f" [FORMULA: {tex}] " if tex else f" {c_txt} "
            else:
                inner += c_txt
            if child.tail:
                inner += child.tail
        return inner

    for idx, el in enumerate(root.iter()):
        tag = _strip_ns(el.tag)
        if tag == "p":
            pid = el.attrib.get("id") or el.attrib.get("{http://www.w3.org/XML/1998/namespace}id") or f"xml_p_{idx}"
            structured = re.sub(r"\s+", " ", render_structured_text(el)).strip()
            if structured:
                xml_paragraphs[pid] = structured
            has_math = any(_strip_ns(d.tag) in ("inline-formula", "disp-formula", "sub", "sup", "tex-math") for d in el.iter())
            if has_math:
                formulas.append({
                    "xml_file": xml_path.name,
                    "paragraph_id": pid,
                    "reconstructed_text": structured[:800],
                })

    # Extract article DOI & title from JATS front matter if present
    article_doi = None
    article_title = None
    for el in root.iter():
        t = _strip_ns(el.tag)
        if t == "article-id" and el.attrib.get("pub-id-type") == "doi" and (el.text or "").strip():
            article_doi = (el.text or "").strip()
        elif t == "article-title" and article_title is None:
            article_title = re.sub(r"\s+", " ", "".join(el.itertext())).strip()

    return {
        "file": xml_path.name,
        "parsed": True,
        "article_doi": article_doi,
        "article_title": article_title,
        "xml_paragraph_count": len(xml_paragraphs),
        "formula_paragraph_count": len(formulas),
        "formulas": formulas,
        "xml_paragraphs": xml_paragraphs,
    }


def _parse_manifest(manifest_path: Optional[Path], case_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Build per-paper document metadata list strictly isolating each paper's DOI,
    title, authors, hash, and license. Root case DOI/title/authors apply ONLY to primary paper.
    """
    docs: List[Dict[str, Any]] = []
    if manifest_path and manifest_path.is_file():
        raw = _load_json(manifest_path)
        items = (
            raw.get("documents")
            or raw.get("papers")
            or raw.get("sources")
            or raw.get("corpus")
            or (raw if isinstance(raw, list) else [])
        )
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            sid = str(item.get("source_id") or item.get("doc_id") or item.get("id") or f"paper_{idx}")
            docs.append({
                "source_id": sid,
                "role": item.get("role") or ("primary" if idx == 1 else "secondary"),
                "doi": item.get("doi"),
                "title": item.get("title"),
                "authors": item.get("authors") or [],
                "year": item.get("year"),
                "license": item.get("license"),
                "source_hash": item.get("source_hash") or item.get("sha256"),
                "material_file": item.get("material_file") or item.get("file"),
            })

    if not docs:
        # Fallback when no corpus-manifest.json exists: bind root metadata strictly to primary only
        docs.append({
            "source_id": str(case_data.get("source_id") or "primary"),
            "role": "primary",
            "doi": case_data.get("doi"),
            "title": case_data.get("title"),
            "authors": case_data.get("authors") or [],
            "year": case_data.get("year"),
            "license": case_data.get("license"),
            "source_hash": None,
            "material_file": "primary-material.json",
        })
    return docs


def ingest_corpus(input_dir: Path, out_dir: Path, case_file: Optional[Path] = None) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)

    resolved_case = case_file if (case_file and case_file.is_file()) else (input_dir / "case.json")
    case_data = _load_json(resolved_case) if resolved_case.is_file() else {}

    all_files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    file_inventory = [
        {"rel_path": str(p.relative_to(input_dir)), "size_bytes": p.stat().st_size, "sha256": _sha256_file(p)}
        for p in all_files
    ]

    # Locate known files (recursively in case Harbor places them under a subfolder)
    def find_by_name(name: str) -> Optional[Path]:
        for p in all_files:
            if p.name.lower() == name.lower():
                return p
        return None

    manifest_path = find_by_name("corpus-manifest.json")
    primary_path = find_by_name("primary-material.json")
    secondary_path = find_by_name("secondary-material.json")
    material_path = find_by_name("material.json")
    xml_files = [p for p in all_files if p.suffix.lower() == ".xml"]
    pdf_files = [p for p in all_files if p.suffix.lower() == ".pdf"]
    image_files = [p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff")]

    documents = _parse_manifest(manifest_path, case_data)
    primary_sid = documents[0]["source_id"] if len(documents) >= 1 else "primary"
    secondary_sid = documents[1]["source_id"] if len(documents) >= 2 else "secondary"

    # Parse paragraphs from primary, secondary, and combined material.json (deduplicating cleanly)
    para_map: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def ingest_file(path: Optional[Path], default_sid: str) -> int:
        if not path or not path.is_file():
            return 0
        raw = _load_json(path)
        recs = _extract_paragraphs_from_material(raw, default_sid, path.name)
        added = 0
        for r in recs:
            key = (r["source_id"], r["paragraph_id"])
            if key not in para_map:
                para_map[key] = r
                added += 1
        return added

    n_primary = ingest_file(primary_path, primary_sid)
    n_secondary = ingest_file(secondary_path, secondary_sid)
    n_combined = ingest_file(material_path, primary_sid)

    # If secondary_path existed but documents only had 1 manifest entry, register secondary cleanly WITHOUT copying paper 1 metadata
    observed_sids = sorted({k[0] for k in para_map.keys()})
    known_sids = {d["source_id"] for d in documents}
    for sid in observed_sids:
        if sid not in known_sids:
            documents.append({
                "source_id": sid,
                "role": "secondary",
                "doi": None,
                "title": None,
                "authors": [],
                "year": None,
                "license": None,
                "source_hash": None,
                "material_file": secondary_path.name if secondary_path else None,
            })

    # Parse JATS XML files for formula & sub/sup verification
    xml_audits = [_parse_jats_xml_formulas(xp) for xp in xml_files]
    # Enrich secondary document metadata from JATS XML only if missing in manifest
    for xa in xml_audits:
        if xa.get("parsed") and len(documents) >= 2:
            if not documents[1].get("doi") and xa.get("article_doi"):
                documents[1]["doi"] = xa["article_doi"]
            if not documents[1].get("title") and xa.get("article_title"):
                documents[1]["title"] = xa["article_title"]

    # Cross-check independent paper validity (distinct source_ids / DOIs / text hashes)
    per_doc_stats: Dict[str, Dict[str, Any]] = {}
    for d in documents:
        sid = d["source_id"]
        d_paras = [v for (s, _), v in para_map.items() if s == sid]
        concat_hash = hashlib.sha256("\n".join(p["verbatim_text"] for p in d_paras).encode("utf-8")).hexdigest()[:16]
        per_doc_stats[sid] = {
            "paragraph_count": len(d_paras),
            "total_chars": sum(len(p["verbatim_text"]) for p in d_paras),
            "content_fingerprint": concat_hash,
        }

    distinct_fingerprints = {st["content_fingerprint"] for st in per_doc_stats.values() if st["paragraph_count"] > 0}
    has_independent_multi_paper = len(distinct_fingerprints) >= 2

    # Boundaries explicitly documented from actual files on disk
    input_boundaries = {
        "location_scheme": "jats_paragraph_id" if not pdf_files else "pdf_or_jats",
        "has_pdf_pages": len(pdf_files) > 0,
        "has_image_pixels": len(image_files) > 0,
        "has_jats_xml_for_formula_check": len(xml_files) > 0,
        "has_independent_multi_paper": has_independent_multi_paper,
        "distinct_paper_count": len(distinct_fingerprints),
        "non_fabricated_location_rule": (
            "Cite every node and edge using (source_id, paragraph_id, verbatim quote). "
            "Do NOT fabricate PDF page numbers (e.g., page 1) because no PDF pages exist in this corpus."
            if not pdf_files else
            "Cite exact source_id, paragraph_id or verified PDF page number, and verbatim quote."
        ),
    }

    paragraphs_list = sorted(para_map.values(), key=lambda x: (x["source_id"], x["paragraph_id"]))

    corpus_index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "input_dir": str(input_dir),
        "file_inventory": file_inventory,
        "input_boundaries": input_boundaries,
        "documents": documents,
        "document_stats": per_doc_stats,
        "ingestion_counts": {
            "from_primary": n_primary,
            "from_secondary": n_secondary,
            "from_material_combined": n_combined,
            "total_indexed_paragraphs": len(paragraphs_list),
        },
        "xml_formula_audits": [
            {k: v for k, v in xa.items() if k != "xml_paragraphs"} for xa in xml_audits
        ],
        "paragraphs": paragraphs_list,
    }

    (out_dir / "corpus_index.json").write_text(
        json.dumps(corpus_index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Also write a compact readable text digest grouped by source_id for fast Agent reading
    digest_lines = [
        f"# Corpus Digest (case_id={corpus_index['case_id']})",
        f"- Location scheme: `{input_boundaries['location_scheme']}` (has_pdf_pages={input_boundaries['has_pdf_pages']})",
        f"- Distinct independent papers: {input_boundaries['distinct_paper_count']}",
        "",
    ]
    for d in documents:
        sid = d["source_id"]
        digest_lines.append(f"## Document `{sid}` (role={d.get('role')}, DOI={d.get('doi')})")
        digest_lines.append(f"- Title: {d.get('title')}")
        digest_lines.append(f"- Authors: {', '.join(d.get('authors') or []) or 'unreported'}")
        digest_lines.append(f"- License: {d.get('license') or 'unreported'}")
        digest_lines.append("")
        for p in paragraphs_list:
            if p["source_id"] == sid:
                digest_lines.append(f"### [{sid} | {p['paragraph_id']} | {p['section']}]")
                digest_lines.append(p["verbatim_text"])
                digest_lines.append("")

    (out_dir / "corpus_digest.md").write_text("\n".join(digest_lines).rstrip() + "\n", encoding="utf-8")
    return corpus_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest multi-paper literature corpus & JATS XML into canonical index.")
    parser.add_argument("--input-dir", required=True, help="Directory containing /input/ files")
    parser.add_argument("--out-dir", required=True, help="Output work directory")
    parser.add_argument("--case-file", default=None, help="Optional explicit path to case.json")
    args = parser.parse_args()

    idx = ingest_corpus(Path(args.input_dir), Path(args.out_dir), Path(args.case_file) if args.case_file else None)
    print(json.dumps({
        "case_id": idx["case_id"],
        "documents": [d["source_id"] for d in idx["documents"]],
        "distinct_paper_count": idx["input_boundaries"]["distinct_paper_count"],
        "total_indexed_paragraphs": idx["ingestion_counts"]["total_indexed_paragraphs"],
        "xml_formula_paragraphs": sum(x.get("formula_paragraph_count", 0) for x in idx["xml_formula_audits"]),
        "has_pdf_pages": idx["input_boundaries"]["has_pdf_pages"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
