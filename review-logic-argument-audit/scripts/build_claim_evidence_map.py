#!/usr/bin/env python3
"""
build_claim_evidence_map.py — Full-document sentence-anchored claim-evidence mapper
for Logic & Argumentation Audit (challenge-16d4414d).

Prevents silent truncation across all manuscript sections, tags causal/correlational/promise/
directional claims and rhetorical protection flags (intentional control arms, explicit
hypotheticals, attributed third-party views), and writes compact logic_digest.md (<= 3 KB).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff\(])")

CAUSAL_RE = re.compile(
    r"\b(?:causes?|caused|proves?|proved|demonstrates?\s+caus|leads?\s+to|drives?|induces?|directly\s+determines?)\b|"
    r"(?:导致|直接引起|证明了|决定了|证实了)",
    re.IGNORECASE,
)
CORR_DESIGN_RE = re.compile(
    r"\b(?:correlat(?:es|ed|ion)|associat(?:es|ed|ion)|cross-?sectional|observational|retrospective)\b|"
    r"(?:相关(?:性)?|关联|横断面|观察性|回顾性)",
    re.IGNORECASE,
)
PROMISE_RE = re.compile(
    r"\b(?:we\s+(?:aim|propose|investigate|evaluate|examine|hypothesize)|this\s+study\s+(?:aims|examines|tests)|objective\s+was)\b|"
    r"(?:本文旨在|本研究拟|旨在探究|研究目的|核心假设)",
    re.IGNORECASE,
)
POS_DIR_RE = re.compile(r"\b(?:increase[ds]?|improve[ds]?|higher|outperform[eds]*|enhanc(?:es|ed))\b|(?:提高|增加|优于|上升|增强)", re.IGNORECASE)
NEG_DIR_RE = re.compile(r"\b(?:decrease[ds]?|reduc(?:es|ed)|lower|worse|inhibit(?:s|ed)|suppress(?:es|ed))\b|(?:降低|减少|下降|低于|抑制)", re.IGNORECASE)

CONTROL_PROT_RE = re.compile(r"\b(?:control\s+group|vehicle|sham|placebo|ablation|baseline\s+model)\b|(?:对照组|空白对照|基线对比|消融实验)", re.IGNORECASE)
HYPOTHETICAL_PROT_RE = re.compile(r"\b(?:assuming\s+that|suppose|if\s+it\s+were|hypothetical(?:ly)?|counterfactual)\b|(?:假设|假定|若在理想条件下|设想情形)", re.IGNORECASE)
THIRD_PARTY_PROT_RE = re.compile(r"(?:\b(?:et\s+al\.?|previous\s+studies|prior\s+work|argued\s+that|claimed\s+that)\b|\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|既往研究|前人认为|有学者提出)", re.IGNORECASE)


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


def _split_sents(text: str) -> List[str]:
    parts = [s.strip() for s in SENT_SPLIT_RE.split(text.strip()) if s.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


def _annotate_sent(sent_id: str, sec: str, txt: str) -> Dict[str, Any]:
    tags: List[str] = []
    if CAUSAL_RE.search(txt):
        tags.append("causal_claim")
    if CORR_DESIGN_RE.search(txt):
        tags.append("correlational_or_observational")
    if PROMISE_RE.search(txt):
        tags.append("research_promise")
    if POS_DIR_RE.search(txt):
        tags.append("dir_positive")
    if NEG_DIR_RE.search(txt):
        tags.append("dir_negative")

    protections: List[str] = []
    if CONTROL_PROT_RE.search(txt):
        protections.append("intentional_control_context")
    if HYPOTHETICAL_PROT_RE.search(txt):
        protections.append("explicit_hypothetical")
    if THIRD_PARTY_PROT_RE.search(txt):
        protections.append("third_party_attribution")

    return {
        "sent_id": sent_id,
        "section": sec,
        "text": txt,
        "tags": tags,
        "protection_flags": protections,
    }


def _add_paras_from_raw(raw: str, fname: str, paras: List[Dict[str, Any]]) -> None:
    sec = "Document"
    for blk in re.split(r"\r?\n\s*\r?\n", raw):
        c = blk.strip()
        if not c:
            continue
        if c.startswith("#"):
            sec = c.splitlines()[0].lstrip("#").strip()[:80]
            if "\n" not in c:
                continue
        pid = f"P{len(paras) + 1:03d}"
        sents = [_annotate_sent(f"{pid}-S{i:02d}", sec, st) for i, st in enumerate(_split_sents(c), 1)]
        paras.append({"para_id": pid, "section": sec, "file": fname, "text": c, "sentences": sents})


def _read_docx(path: Path, paras: List[Dict[str, Any]], warnings: List[str]) -> None:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        sec = "Document"
        for p in root.findall(".//w:body/w:p", ns):
            txt = re.sub(r"\s+", " ", "".join(t.text for t in p.findall(".//w:t", ns) if t.text)).strip()
            if not txt:
                continue
            ps = p.find("./w:pPr/w:pStyle", ns)
            if ps is not None and ("Heading" in ps.attrib.get(f"{{{ns['w']}}}val", "") or "Title" in ps.attrib.get(f"{{{ns['w']}}}val", "")):
                sec = txt[:80]
            pid = f"P{len(paras) + 1:03d}"
            sents = [_annotate_sent(f"{pid}-S{i:02d}", sec, st) for i, st in enumerate(_split_sents(txt), 1)]
            paras.append({"para_id": pid, "section": sec, "file": path.name, "text": txt, "sentences": sents})
    except Exception as exc:
        warnings.append(f"DOCX read failed ({path.name}): {exc}")


def _read_pdf(path: Path, paras: List[Dict[str, Any]], warnings: List[str]) -> None:
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(path))
        if doc.needs_pass:
            doc.close()
            warnings.append(f"Encrypted PDF truncated/unreadable: {path.name}")
            return
        for pno in range(len(doc)):
            txt = doc[pno].get_text("text").strip()
            if len(txt) < 25:
                warnings.append(f"Page {pno + 1} of {path.name} has minimal text (scanned image); full-text coverage incomplete.")
            for blk in re.split(r"\n\s*\n", txt):
                c = re.sub(r"\s+", " ", blk).strip()
                if len(c) < 5:
                    continue
                pid = f"P{len(paras) + 1:03d}"
                sec = f"Page {pno + 1}"
                sents = [_annotate_sent(f"{pid}-S{i:02d}", sec, st) for i, st in enumerate(_split_sents(c), 1)]
                paras.append({"para_id": pid, "section": sec, "page": pno + 1, "file": path.name, "text": c, "sentences": sents})
        doc.close()
    else:
        warnings.append(f"PDF backend unavailable for {path.name}; coverage incomplete.")


def build_map(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    paras: List[Dict[str, Any]] = []
    warnings: List[str] = []
    source_files: List[str] = []

    for dk in ("manuscript", "manuscript_text", "paper_text", "text"):
        v = case_data.get(dk)
        if isinstance(v, str) and v.strip():
            _add_paras_from_raw(v, "case.json", paras)

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        sfx = p.suffix.lower()
        if sfx in (".md", ".txt"):
            _add_paras_from_raw(p.read_text(encoding="utf-8", errors="replace"), rel, paras)
            source_files.append(rel)
        elif sfx == ".docx":
            _read_docx(p, paras, warnings)
            source_files.append(rel)
        elif sfx == ".pdf":
            _read_pdf(p, paras, warnings)
            source_files.append(rel)
        elif sfx == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            source_files.append(rel)
            if isinstance(obj, dict):
                for key in ("title", "abstract"):
                    if isinstance(obj.get(key), str) and obj[key].strip():
                        pid = f"P{len(paras) + 1:03d}"
                        sents = [_annotate_sent(f"{pid}-S{i:02d}", key.title(), st) for i, st in enumerate(_split_sents(obj[key]), 1)]
                        paras.append({"para_id": pid, "section": key.title(), "file": rel, "text": obj[key].strip(), "sentences": sents})
                for key in ("paragraphs", "sections", "manuscript", "blocks"):
                    val = obj.get(key)
                    if isinstance(val, str):
                        _add_paras_from_raw(val, rel, paras)
                    elif isinstance(val, list):
                        for it in val:
                            if isinstance(it, str) and it.strip():
                                pid = f"P{len(paras) + 1:03d}"
                                sents = [_annotate_sent(f"{pid}-S{i:02d}", "Body", st) for i, st in enumerate(_split_sents(it), 1)]
                                paras.append({"para_id": pid, "section": "Body", "file": rel, "text": it.strip(), "sentences": sents})
                            elif isinstance(it, dict):
                                sec = str(it.get("section") or it.get("heading") or it.get("title") or "Body")
                                if isinstance(it.get("paragraphs"), list):
                                    for sub in it["paragraphs"]:
                                        stxt = sub if isinstance(sub, str) else str(sub.get("text", ""))
                                        if stxt.strip():
                                            pid = f"P{len(paras) + 1:03d}"
                                            sents = [_annotate_sent(f"{pid}-S{i:02d}", sec, st) for i, st in enumerate(_split_sents(stxt), 1)]
                                            paras.append({"para_id": pid, "section": sec, "file": rel, "text": stxt.strip(), "sentences": sents})
                                else:
                                    stxt = str(it.get("text") or it.get("content") or "").strip()
                                    if stxt:
                                        pid = f"P{len(paras) + 1:03d}"
                                        sents = [_annotate_sent(f"{pid}-S{i:02d}", sec, st) for i, st in enumerate(_split_sents(stxt), 1)]
                                        paras.append({"para_id": pid, "section": sec, "file": rel, "text": stxt, "sentences": sents})

    all_sents = [s for p in paras for s in p["sentences"]]
    sec_counts = Counter(p["section"] for p in paras)
    causal_sents = [s for s in all_sents if "causal_claim" in s["tags"]]
    corr_sents = [s for s in all_sents if "correlational_or_observational" in s["tags"]]
    promise_sents = [s for s in all_sents if "research_promise" in s["tags"]]
    protected_sents = [s for s in all_sents if s["protection_flags"]]

    full_coverage = len(warnings) == 0 and len(paras) > 0
    abstract_nums = sorted({m.group(0) for s in all_sents if "abstract" in s["section"].lower() or "摘要" in s["section"] for m in re.finditer(r"[-+]?\d+(?:\.\d+)?%?", s["text"])})
    results_nums = sorted({m.group(0) for s in all_sents if any(w in s["section"].lower() for w in ("result", "conclusion", "discussion", "结果", "结论", "讨论")) for m in re.finditer(r"[-+]?\d+(?:\.\d+)?%?", s["text"])})
    fig_tab_mentions = sorted({m.group(0).strip() for s in all_sents for m in re.finditer(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*[A-Za-z]?\d+", s["text"], re.I)})
    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_keys": _extract_contract_keys(case_data),
        "source_files": source_files,
        "full_coverage_verified": full_coverage,
        "warnings": warnings,
        "section_counts": dict(sec_counts),
        "abstract_numbers": abstract_nums[:20],
        "results_numbers": results_nums[:20],
        "figure_table_mentions": fig_tab_mentions[:20],
        "paragraph_count": len(paras),
        "sentence_count": len(all_sents),
        "paragraphs": paras,
    }
    (out_dir / "claim_evidence_map.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Logic & Argumentation Map Digest (`case_id={payload['case_id']}`)",
        f"- **Files**: {source_files} | **Coverage**: `{'FULL' if full_coverage else 'PARTIAL'}` | **Paragraphs**: {len(paras)} | **Sentences**: {len(all_sents)}",
        f"- **Required `output_contract` fields**: `{payload['output_contract_keys']}`",
        "- **6 Required Audit Facets**: `事实核验` · `引用支持` · `方法设计` · `统计报告` · `论证链` · `学术规范`",
        f"- **Cross-Section Anchors**: Abstract nums={abstract_nums[:8]} vs Results nums={results_nums[:8]} | Fig/Tab={fig_tab_mentions[:8]}",
        "\n## Section Coverage",
    ]
    for sec, cnt in list(sec_counts.items())[:14]:
        lines.append(f"- `{sec}`: {cnt} paragraph(s)")
    lines.append("\n## Key Rhetorical Signals")
    lines.append(f"- **Research promises**: {len(promise_sents)} | **Causal wording**: {len(causal_sents)} | **Correlational/observational cues**: {len(corr_sents)} | **Protected contexts (control/hypothetical/3rd-party)**: {len(protected_sents)}")
    for s in promise_sents[:4]:
        lines.append(f"  - Promise `{s['sent_id']}` ({s['section']}): {s['text'][:115]}")
    for s in causal_sents[:5]:
        lines.append(f"  - Causal `{s['sent_id']}` ({s['section']}, prot={s['protection_flags']}): {s['text'][:115]}")
    for s in protected_sents[:4]:
        lines.append(f"  - Protected `{s['sent_id']}` ({s['protection_flags']}): {s['text'][:115]}")
    if warnings:
        lines.append("\n## Coverage Warnings (Log in `uncertainty`)")
        for w in warnings[:6]:
            lines.append(f"- {w}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `claim_evidence_map.json` for full sentence index)\n"
    (out_dir / "logic_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": payload["case_id"],
        "full_coverage_verified": full_coverage,
        "paragraph_count": len(paras),
        "sentence_count": len(all_sents),
        "sections": list(sec_counts.keys()),
        "digest_path": str(out_dir / "logic_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build sentence-anchored claim-evidence map.")
    parser.add_argument("--input-dir", required=True, help="Input directory (/input)")
    parser.add_argument("--out-dir", required=True, help="Work directory (/app/work/logic)")
    args = parser.parse_args()
    summary = build_map(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
