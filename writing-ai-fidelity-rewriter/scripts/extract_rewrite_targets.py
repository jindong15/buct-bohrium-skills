#!/usr/bin/env python3
"""
extract_rewrite_targets.py — Extracts numbered editing targets (E01-E09) and yellow
highlighted runs from .docx / input.json, isolating read-only context and anchoring
numbers, citations, and research-stage states for ai-e194e609.

Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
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
    r"(?:拟开展|拟验证|概念方案|待冻结|尚未开展|暂未|构造示例|假定情形|计划|proposed|conceptual|to\s+be\s+frozen|unstarted|planned|constructed\s+example|illustrative)",
    re.IGNORECASE,
)
YELLOW_VALS = {"yellow", "ffff00", "fff000", "ffeb3b", "lightyellow"}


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


def _parse_docx(path: Path) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    with zipfile.ZipFile(path, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for idx, p_el in enumerate(root.findall(".//w:body/w:p", ns), 1):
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
        tids = TARGET_ID_RE.findall(txt)
        paras.append({
            "para_index": idx,
            "text": txt,
            "highlighted_spans": [h for h in hl_runs if h],
            "target_ids": tids,
        })
    return paras


def extract_targets(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("input.json", "case.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    all_paras: List[Dict[str, Any]] = []
    docx_files = [p for p in files if p.suffix.lower() == ".docx"]
    for dp in docx_files:
        all_paras.extend(_parse_docx(dp))

    targets: List[Dict[str, Any]] = []
    readonly: List[Dict[str, Any]] = []
    seen = set()

    for i, p in enumerate(all_paras):
        txt = p["text"]
        tids = p["target_ids"]
        if tids or p["highlighted_spans"]:
            tid = tids[0] if tids else f"E{len(targets) + 1:02d}"
            if tid in seen:
                tid = f"{tid}_{i + 1}"
            seen.add(tid)
            # Strip bare target prefix when counting protected numbers if helpful, keep exact numbers in body
            body_for_nums = TARGET_ID_RE.sub("", txt)
            nums = sorted(set(NUM_RE.findall(body_for_nums)))
            cites = sorted(set(CITE_RE.findall(txt)))
            planned_cues = sorted(set(m.group(0) for m in PLANNED_RE.finditer(txt)))
            targets.append({
                "target_id": tid,
                "para_index": p["para_index"],
                "original_text": txt,
                "highlighted_spans": p["highlighted_spans"],
                "protected_numbers": nums,
                "protected_citations": cites,
                "research_status_cues": planned_cues,
                "prev_readonly": all_paras[i - 1]["text"] if i > 0 else "",
                "next_readonly": all_paras[i + 1]["text"] if i + 1 < len(all_paras) else "",
            })
        else:
            readonly.append({"para_index": p["para_index"], "text": txt})

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "docx_files": [dp.name for dp in docx_files],
        "target_ids": [t["target_id"] for t in targets],
        "targets": targets,
        "readonly_count": len(readonly),
        "readonly_paragraphs": readonly,
    }
    (out_dir / "targets_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Fidelity Rewrite Digest (`case_id={payload['case_id']}`)",
        f"- **DOCX**: {payload['docx_files']} | **Targets**: `{payload['target_ids']}` | **Read-only out-of-scope paragraphs**: {len(readonly)}",
        "- **Hard Rule**: Edit ONLY listed target IDs; NEVER turn `research_status_cues` (planned/conceptual/constructed) into completed findings!",
        "\n## Target Passages",
    ]
    for t in targets[:12]:
        lines.append(
            f"- `{t['target_id']}` (status_cues={t['research_status_cues']}, nums={t['protected_numbers'][:6]}, cites={t['protected_citations']}): {t['original_text'][:115]}"
        )

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `targets_index.json`)\n"
    (out_dir / "rewrite_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": payload["case_id"],
        "target_count": len(targets),
        "target_ids": payload["target_ids"],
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
