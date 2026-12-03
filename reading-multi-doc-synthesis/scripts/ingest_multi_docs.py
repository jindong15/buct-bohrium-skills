#!/usr/bin/env python3
"""
ingest_multi_docs.py — Multi-document comparison workorder & corpus indexer
with 6-axis pre-synthesis comparability signals (challenge-95061011).

Pure Python 3.8+ stdlib (+ optional pymupdf, zipfile/xml docx).
Outputs:
  - corpus_paragraphs.json: indexed by (source_document_id, paragraph_id)
  - multi_doc_digest.md: compact <= 3 KB synthesis & comparability overview
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


UNIT_VAL_RE = re.compile(
    r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mg\s*L\^-?1|mg/L|mmol/g|mol/kg|min\^-?1|h\^-?1|kJ/mol|nm|°C|K|bar|W|mW/cm2)",
    re.IGNORECASE,
)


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
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return sorted(keys)


def _read_docx_paras(path: Path, doc_id: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    paras: List[Dict[str, Any]] = []
    warnings: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        idx = 0
        for p in root.findall(".//w:body/w:p", ns):
            t = re.sub(r"\s+", " ", "".join(el.text for el in p.findall(".//w:t", ns) if el.text)).strip()
            if len(t) >= 3:
                idx += 1
                paras.append({"source_document_id": doc_id, "paragraph_id": f"{doc_id}_p{idx:03d}", "section": "body", "text": t, "file": path.name})
    except Exception as exc:
        warnings.append(f"DOCX read error ({path.name}): {exc}")
    return paras, warnings


def _read_pdf_paras(path: Path, doc_id: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    paras: List[Dict[str, Any]] = []
    warnings: List[str] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(path))
        if doc.needs_pass:
            doc.close()
            return [], [f"Encrypted PDF: {path.name}"]
        idx = 0
        for pno in range(len(doc)):
            txt = doc[pno].get_text("text").strip()
            if len(txt) < 25:
                warnings.append(f"Low text layer on p.{pno + 1} of {path.name}")
            for blk in re.split(r"\n\s*\n", txt):
                c = re.sub(r"\s+", " ", blk).strip()
                if len(c) >= 5:
                    idx += 1
                    paras.append({"source_document_id": doc_id, "paragraph_id": f"{doc_id}_p{idx:03d}", "section": f"p.{pno + 1}", "text": c, "file": path.name})
        doc.close()
        return paras, warnings
    warnings.append(f"No PDF backend for {path.name}")
    return [], warnings


def _parse_json_corpus(path: Path) -> List[Dict[str, Any]]:
    obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    paras: List[Dict[str, Any]] = []
    fallback_did = path.stem

    def add_p(did: str, pid: Optional[str], sec: str, txt: str, idx: int) -> None:
        clean = txt.strip()
        if clean:
            paras.append({
                "source_document_id": str(did),
                "paragraph_id": str(pid or f"{did}_p{idx:03d}"),
                "section": str(sec or "body"),
                "text": clean,
                "file": path.name,
            })

    if isinstance(obj, dict):
        docs = obj.get("documents") or obj.get("papers") or obj.get("corpus")
        if isinstance(docs, list):
            for di, d in enumerate(docs, 1):
                if not isinstance(d, dict):
                    continue
                did = str(d.get("source_document_id") or d.get("source_id") or d.get("doc_id") or d.get("id") or f"doc_{di}")
                if isinstance(d.get("abstract"), str):
                    add_p(did, f"{did}_abs", "Abstract", d["abstract"], 0)
                for p_i, p in enumerate(d.get("paragraphs") or d.get("blocks") or [], 1):
                    if isinstance(p, str):
                        add_p(did, None, "body", p, p_i)
                    elif isinstance(p, dict):
                        add_p(did, p.get("paragraph_id") or p.get("para_id") or p.get("id"), p.get("section") or "body", str(p.get("text") or p.get("content") or ""), p_i)
                for s_i, sec in enumerate(d.get("sections") or [], 1):
                    if isinstance(sec, dict):
                        sname = str(sec.get("title") or sec.get("heading") or f"sec_{s_i}")
                        for p_i, p in enumerate(sec.get("paragraphs") or [], 1):
                            if isinstance(p, str):
                                add_p(did, None, sname, p, p_i)
                            elif isinstance(p, dict):
                                add_p(did, p.get("paragraph_id") or p.get("id"), sname, str(p.get("text") or ""), p_i)
        top_did = str(obj.get("source_document_id") or obj.get("source_id") or obj.get("doc_id") or fallback_did)
        for p_i, p in enumerate(obj.get("paragraphs") or obj.get("segments") or [], 1):
            if isinstance(p, str):
                add_p(top_did, None, "body", p, p_i)
            elif isinstance(p, dict):
                add_p(str(p.get("source_document_id") or p.get("source_id") or top_did), p.get("paragraph_id") or p.get("para_id") or p.get("id"), p.get("section") or "body", str(p.get("text") or p.get("content") or ""), p_i)
    elif isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, dict):
                did = str(item.get("source_document_id") or item.get("source_id") or item.get("doc_id") or fallback_did)
                add_p(did, item.get("paragraph_id") or item.get("para_id") or item.get("id"), item.get("section") or "body", str(item.get("text") or item.get("content") or ""), i)
    return paras


def ingest(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    wo_path = next((p for p in files if "comparison-workorder" in p.name.lower() and p.suffix.lower() == ".json"), None)
    workorder = json.loads(wo_path.read_text(encoding="utf-8", errors="replace")) if wo_path else {}

    paras: List[Dict[str, Any]] = []
    warnings: List[str] = []
    seen_keys: Set[Tuple[str, str]] = set()
    source_files: List[str] = []

    def _extend(items: List[Dict[str, Any]]) -> None:
        for it in items:
            key = (it["source_document_id"], it["paragraph_id"])
            if key not in seen_keys:
                seen_keys.add(key)
                paras.append(it)

    for p in files:
        low = p.name.lower()
        if low in ("case.json", "task.md", "comparison-workorder.json", "corpus-manifest.json"):
            continue
        rel = str(p.relative_to(input_dir))
        sfx = p.suffix.lower()
        if sfx == ".json":
            _extend(_parse_json_corpus(p))
            source_files.append(rel)
        elif sfx == ".docx":
            ps, ws = _read_docx_paras(p, p.stem)
            _extend(ps)
            warnings.extend(ws)
            source_files.append(rel)
        elif sfx == ".pdf":
            ps, ws = _read_pdf_paras(p, p.stem)
            _extend(ps)
            warnings.extend(ws)
            source_files.append(rel)
        elif sfx in (".md", ".txt"):
            did = p.stem
            items = []
            for idx, blk in enumerate(re.split(r"\r?\n\s*\r?\n", p.read_text(encoding="utf-8", errors="replace")), 1):
                c = blk.strip()
                if c:
                    items.append({"source_document_id": did, "paragraph_id": f"{did}_p{idx:03d}", "section": "body", "text": c, "file": rel})
            _extend(items)
            source_files.append(rel)

    # Fallback: paragraphs embedded directly in case.json or workorder
    if not paras:
        for obj in (case_data, workorder):
            if isinstance(obj.get("documents"), list):
                tmp_path = out_dir / "_tmp_embedded.json"
                tmp_path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
                _extend(_parse_json_corpus(tmp_path))
                tmp_path.unlink(missing_ok=True)

    # Group per document & detect quantitative units
    doc_ids = sorted({p["source_document_id"] for p in paras})
    per_doc: Dict[str, Any] = {}
    all_units: Set[str] = set()
    for did in doc_ids:
        dparas = [p for p in paras if p["source_document_id"] == did]
        joined = "\n".join(p["text"] for p in dparas)
        units_found = sorted({m.group(2) for m in UNIT_VAL_RE.finditer(joined)})
        all_units.update(units_found)
        fp = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
        per_doc[did] = {
            "paragraph_count": len(dparas),
            "units_detected": units_found,
            "fingerprint": fp,
        }

    index_payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or workorder.get("case_id") or "",
        "output_contract_keys": _extract_contract_keys(case_data),
        "workorder": workorder,
        "document_ids": doc_ids,
        "per_doc_summary": per_doc,
        "all_units_detected": sorted(all_units),
        "source_files": source_files,
        "warnings": warnings,
        "paragraphs": paras,
    }
    (out_dir / "corpus_paragraphs.json").write_text(json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    lines = [
        f"# Multi-Document Synthesis Digest (`case_id={index_payload['case_id']}`)",
        f"- **Workorder**: `{'present' if workorder else 'absent'}` | **Documents**: {len(doc_ids)} ({doc_ids}) | **Paragraphs**: {len(paras)}",
        f"- **Required `output_contract` fields**: `{index_payload['output_contract_keys']}`",
        f"- **Distinct quantitative units across docs**: `{sorted(all_units)}` (test unit & condition comparability BEFORE pooling!)",
        "\n## Per-Document Coverage & Unit Check",
    ]
    for did in doc_ids:
        st = per_doc[did]
        first_p = next((p for p in paras if p["source_document_id"] == did), None)
        preview = first_p["text"][:100] if first_p else ""
        lines.append(f"- `{did}` ({st['paragraph_count']} para, units={st['units_detected']}, hash={st['fingerprint']}): {preview}...")
    if workorder:
        wo_str = json.dumps(workorder, ensure_ascii=False)[:450]
        lines.append(f"\n## Workorder Preview\n```json\n{wo_str}\n```")
    if warnings:
        lines.append("\n## Warnings")
        for w in warnings[:6]:
            lines.append(f"- {w}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `corpus_paragraphs.json` for full paragraphs)\n"
    (out_dir / "multi_doc_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": index_payload["case_id"],
        "document_count": len(doc_ids),
        "paragraph_count": len(paras),
        "units_detected": sorted(all_units),
        "digest_path": str(out_dir / "multi_doc_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest multi-document comparison workorder & corpus.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    summary = ingest(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
