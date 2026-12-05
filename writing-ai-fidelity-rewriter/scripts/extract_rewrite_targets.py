#!/usr/bin/env python3
"""
extract_rewrite_targets.py — Extracts numbered editing targets (E01-E09) and yellow
highlighted runs from .docx / input.json, isolating read-only context and anchoring
numbers, citations, comparators, exceptions, attribution cues, source SHA-256 hashes,
and research-stage states for ai-e194e609.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List


TARGET_ID_RE = re.compile(r"\b(E\d{2})\b")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
CITE_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\)")
PLANNED_RE = re.compile(
    r"(?:拟开展|拟验证|概念方案|待冻结|尚未开展|暂未|构造示例|假定情形|计划|proposed|conceptual|to\s+be\s+frozen|unstarted|planned|constructed\s+example|illustrative|hypothetical)",
    re.IGNORECASE,
)
EXCEPTION_RE = re.compile(
    r"(?:除了|除(?=[^，。]{1,20}外)|例外|不同于|除外|except|exception|other\s+than|unlike|null\s+model|零模型)",
    re.IGNORECASE,
)
COMPARATOR_RE = re.compile(
    r"(?:高于|低于|大于|小于|优于|弱于|增加|减少|正相关|负相关|higher\s+than|lower\s+than|greater\s+than|less\s+than|positive|negative|increase[ds]?|decrease[ds]?)",
    re.IGNORECASE,
)
ATTRIBUTION_RE = re.compile(
    r"(?:自述|访谈|问卷|self-report(?:ed)?|interview|perceived|perception|transcript|observed|实测|互动序列)",
    re.IGNORECASE,
)
YELLOW_VALS = {"yellow", "ffff00", "fff000", "ffeb3b", "lightyellow"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_yellow_run(r_el: ET.Element, ns: Dict[str, str]) -> bool:
    rpr = r_el.find("./w:rPr", ns)
    if rpr is None:
        return False
    hl = rpr.find("./w:highlight", ns)
    if hl is not None and ("yellow" in str(hl.attrib.get(f"{{{ns['w']}}}val", "")).lower()):
        return True
    shd = rpr.find("./w:shd", ns)
    if shd is not None and str(shd.attrib.get(f"{{{ns['w']}}}fill", "")).lower() in YELLOW_VALS:
        return True
    return False


def _extract_paras_from_elements(p_els: List[ET.Element], ns: Dict[str, str], start_idx: int = 1) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    idx = start_idx - 1
    for p_el in p_els:
        parts, hl_runs, cur = [], [], []
        for r_el in p_el.findall(".//w:r", ns):
            t = "".join(x.text for x in r_el.findall(".//w:t", ns) if x.text)
            if not t:
                continue
            parts.append(t)
            if _is_yellow_run(r_el, ns):
                cur.append(t)
            elif cur:
                hl_runs.append("".join(cur).strip())
                cur = []
        if cur:
            hl_runs.append("".join(cur).strip())
        txt = re.sub(r"\s+", " ", "".join(parts)).strip()
        if not txt:
            continue
        idx += 1
        tids = TARGET_ID_RE.findall(txt)
        paras.append({
            "para_index": idx,
            "text": txt,
            "highlighted_spans": [h for h in hl_runs if h],
            "target_ids": tids,
        })
    return paras


def _parse_docx(path: Path) -> List[Dict[str, Any]]:
    with zipfile.ZipFile(path, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    body_paras = _extract_paras_from_elements(root.findall("./w:body/w:p", ns), ns, start_idx=1)
    has_targets = any(p["target_ids"] or p["highlighted_spans"] for p in body_paras)
    if has_targets:
        return body_paras
    # Fallback to table paragraphs only if fewer than 1 highlighted/target paragraph found in direct body
    tbl_paras = _extract_paras_from_elements(root.findall(".//w:body//w:tbl//w:p", ns), ns, start_idx=len(body_paras) + 1)
    return body_paras + tbl_paras


def _detect_lang(text: str) -> str:
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    return "zh" if zh >= en * 0.25 else "en"


def extract_targets(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("input.json", "case.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    notes: List[str] = []
    for key in ("editing_requirements", "requirements", "instruction", "task", "notes"):
        val = case_data.get(key)
        if val:
            notes.append(f"{key}: {str(val)[:300]}")

    all_paras: List[Dict[str, Any]] = []
    source_hashes: Dict[str, str] = {}
    docx_files = [p for p in files if p.suffix.lower() == ".docx"]
    for dp in docx_files:
        source_hashes[dp.name] = _sha256(dp)
        all_paras.extend(_parse_docx(dp))

    # Deduplicate target IDs cleanly: prefer highlighted paragraph, then longer body paragraph
    best_by_tid: Dict[str, int] = {}
    for i, p in enumerate(all_paras):
        for tid in p["target_ids"]:
            if tid not in best_by_tid:
                best_by_tid[tid] = i
            else:
                prev_p = all_paras[best_by_tid[tid]]
                prev_score = (1 if prev_p["highlighted_spans"] else 0, len(prev_p["text"]))
                cur_score = (1 if p["highlighted_spans"] else 0, len(p["text"]))
                if cur_score > prev_score:
                    best_by_tid[tid] = i

    selected_indices: Dict[int, str] = {idx: tid for tid, idx in best_by_tid.items()}

    targets: List[Dict[str, Any]] = []
    readonly: List[Dict[str, Any]] = []

    for i, p in enumerate(all_paras):
        txt = p["text"]
        tids = p["target_ids"]
        if i in selected_indices:
            tid = selected_indices[i]
        elif not tids and p["highlighted_spans"]:
            tid = f"E{len(targets) + 1:02d}"
            while tid in best_by_tid:
                tid = f"E{len(targets) + 2:02d}"
            best_by_tid[tid] = i
        else:
            readonly.append({"para_index": p["para_index"], "text": txt})
            continue

        body_for_nums = TARGET_ID_RE.sub("", txt)
        nums = sorted(set(NUM_RE.findall(body_for_nums)))
        cites = sorted(set(CITE_RE.findall(txt)))
        planned_cues = sorted(set(m.group(0) for m in PLANNED_RE.finditer(txt)))
        exception_cues = sorted(set(m.group(0) for m in EXCEPTION_RE.finditer(txt)))
        comparator_cues = sorted(set(m.group(0) for m in COMPARATOR_RE.finditer(txt)))
        attribution_cues = sorted(set(m.group(0) for m in ATTRIBUTION_RE.finditer(txt)))
        targets.append({
            "target_id": tid,
            "lang": _detect_lang(txt),
            "para_index": p["para_index"],
            "original_text": txt,
            "highlighted_spans": p["highlighted_spans"],
            "protected_numbers": nums,
            "protected_citations": cites,
            "research_status_cues": planned_cues,
            "exception_cues": exception_cues,
            "comparator_cues": comparator_cues,
            "attribution_cues": attribution_cues,
            "prev_readonly": all_paras[i - 1]["text"] if i > 0 else "",
            "next_readonly": all_paras[i + 1]["text"] if i + 1 < len(all_paras) else "",
        })

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "case_notes": notes,
        "docx_files": [dp.name for dp in docx_files],
        "source_hashes": source_hashes,
        "target_ids": [t["target_id"] for t in targets],
        "targets": targets,
        "readonly_count": len(readonly),
        "readonly_paragraphs": readonly,
    }
    (out_dir / "targets_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Fidelity Rewrite Digest (`case_id={payload['case_id']}`)",
        f"- **DOCX**: {payload['docx_files']} | **Targets**: `{payload['target_ids']}` | **Read-only paragraphs**: {len(readonly)}",
        "- **Hard Cap**: Edit ONLY listed target IDs; NEVER escalate `research_status_cues`, flip `comparator_cues`, drop `exception_cues`/`protected_numbers`/`protected_citations`, or merge `attribution_cues`.",
    ]
    if notes:
        lines.append("- **Case Notes**: " + " | ".join(notes)[:320])
    lines.append("\n## Target Passages")
    for t in targets[:12]:
        lines.append(
            f"- `{t['target_id']}` [{t['lang']}] status={t['research_status_cues']} exc={t['exception_cues']} comp={t['comparator_cues']} attr={t['attribution_cues']} nums={t['protected_numbers'][:5]} cites={t['protected_citations']}: {t['original_text'][:95]}"
        )

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `targets_index.json`)\n"
    (out_dir / "rewrite_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": payload["case_id"],
        "target_count": len(targets),
        "target_ids": payload["target_ids"],
        "source_hashes": source_hashes,
        "digest_path": str(out_dir / "rewrite_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract numbered yellow-highlighted rewrite targets.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(extract_targets(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
