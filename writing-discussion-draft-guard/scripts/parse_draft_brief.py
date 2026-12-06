#!/usr/bin/env python3
"""
parse_draft_brief.py — Discovers research records, collaborator outlines, style/length
constraints, and common/output-requirements.md for challenge-b54a152b.

Classifies outline points into:
  - ESTABLISHED_FACT
  - UNVERIFIED_QUESTION
  - FUTURE_RECOMMENDATION
Extracts protected design/negative/limitation/numeric anchors and emits compact
`draft_digest.md` (<= 3 KB) + `brief_analysis.json`. Pure Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set


NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
PVAL_RE = re.compile(r"\bp\s*[<=>≤≥]\s*0?\.\d+\b", re.IGNORECASE)
DESIGN_RE = re.compile(
    r"(?:non-?randomized|observational|retrospective|cross-sectional|single-?center|pilot\s+study|small\s+sample|"
    r"非随机|观察性|回顾性|横断面|单中心|探索性研究|小样本|未设盲)",
    re.IGNORECASE,
)
NEGATIVE_RE = re.compile(
    r"(?:no\s+significant(?:\s+difference)?|not\s+statistically\s+significant|did\s+not\s+differ|null\s+result|"
    r"无显著差异|未达(?:到)?统计学显著|阴性结果|未见显著改善|无明显相关性)",
    re.IGNORECASE,
)
LIMIT_RE = re.compile(
    r"(?:limitation|short\s+follow-?up|missing\s+data|detection\s+limit|"
    r"局限(?:性)?|随访时间较短|失访|检出限|样本量受限)",
    re.IGNORECASE,
)

QUESTION_CUE_RE = re.compile(
    r"(?:待核实|有待检验|是否|会不会|尚不清楚|待确认|could\s+there\s+be|whether|unverified|open\s+question|hypothesi[sz]e|\?|？)",
    re.IGNORECASE,
)
FUTURE_CUE_RE = re.compile(
    r"(?:future\s+(?:work|study|research|validation)|prospective\s+trial|next\s+step|recommend(?:ed)?\s+to|"
    r"未来(?:研究|工作|验证)|后续(?:工作|研究|建议)|进一步(?:验证|开展))",
    re.IGNORECASE,
)


def _read_docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        return "\n\n".join(
            "".join(t.text for t in p.findall(".//w:t", ns) if t.text).strip()
            for p in root.findall(".//w:body//w:p", ns)
            if "".join(t.text for t in p.findall(".//w:t", ns) if t.text).strip()
        )
    except Exception:
        return ""


def _read_any(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return _read_docx_text(path)
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_contract_keys(obj: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = obj.get("output_contract")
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
    return keys


def _classify_outline_item(item_obj: Any) -> Dict[str, Any]:
    if isinstance(item_obj, dict):
        text = str(item_obj.get("text") or item_obj.get("point") or item_obj.get("content") or "").strip()
        status = str(item_obj.get("source_status") or item_obj.get("status") or item_obj.get("type") or "").lower()
        if any(w in status for w in ("unverified", "open", "question", "hypothesis", "待核实", "未证实", "假设")):
            cat = "UNVERIFIED_QUESTION"
        elif any(w in status for w in ("future", "recommend", "next", "建议", "展望", "后续")):
            cat = "FUTURE_RECOMMENDATION"
        elif any(w in status for w in ("fact", "verified", "established", "confirmed", "已证实", "事实", "结果")):
            cat = "ESTABLISHED_FACT"
        else:
            cat = _classify_text_fallback(text)
        return {"text": text, "declared_status": status or None, "category": cat}
    text = str(item_obj).strip()
    return {"text": text, "declared_status": None, "category": _classify_text_fallback(text)}


def _classify_text_fallback(text: str) -> str:
    if QUESTION_CUE_RE.search(text):
        return "UNVERIFIED_QUESTION"
    if FUTURE_CUE_RE.search(text):
        return "FUTURE_RECOMMENDATION"
    return "ESTABLISHED_FACT"


def parse_brief(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("input.json", "case.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    records_text = ""
    outline_items: List[Dict[str, Any]] = []
    style_req = ""
    loaded_files: List[str] = []
    contract_keys = _extract_contract_keys(case_data)

    for rk in ("study_records", "research_records", "records", "materials", "facts"):
        v = case_data.get(rk)
        if isinstance(v, str) and v.strip():
            records_text += ("\n\n" if records_text else "") + v.strip()
        elif isinstance(v, (dict, list)):
            records_text += ("\n\n" if records_text else "") + json.dumps(v, ensure_ascii=False, indent=2)

    for ok in ("outline", "discussion_outline", "outline_points"):
        v = case_data.get(ok)
        if isinstance(v, list):
            for it in v:
                outline_items.append(_classify_outline_item(it))
        elif isinstance(v, str) and v.strip():
            for line in v.splitlines():
                c = line.strip(" -*\t")
                if c:
                    outline_items.append(_classify_outline_item(c))

    for sk in ("style_requirements", "writing_requirements", "constraints", "scope", "style"):
        v = case_data.get(sk)
        if isinstance(v, str) and v.strip():
            style_req += ("\n" if style_req else "") + v.strip()
        elif isinstance(v, dict):
            style_req += ("\n" if style_req else "") + json.dumps(v, ensure_ascii=False)

    for p in files:
        low = p.name.lower()
        rel = str(p.relative_to(input_dir))
        if low in ("case.json", "input.json", "task.md"):
            continue
        loaded_files.append(rel)
        if "output-requirements" in low or "task-instruction" in low:
            txt = _read_any(p)
            style_req += ("\n" if style_req else "") + txt[:1200]
            for m in re.finditer(r"\b(case_id|result|evidence|status|uncertainties)\b", txt):
                contract_keys.add(m.group(1))
        elif p.suffix.lower() == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(obj, dict):
                if any(w in low for w in ("outline", "提纲")) or "outline" in obj:
                    raw_ol = obj.get("outline") or obj.get("points") or obj.get("items") or []
                    if isinstance(raw_ol, list):
                        for it in raw_ol:
                            outline_items.append(_classify_outline_item(it))
                else:
                    records_text += ("\n\n" if records_text else "") + json.dumps(obj, ensure_ascii=False, indent=2)
            elif isinstance(obj, list) and any(w in low for w in ("outline", "提纲")):
                for it in obj:
                    outline_items.append(_classify_outline_item(it))
        elif p.suffix.lower() in (".md", ".txt", ".docx"):
            txt = _read_any(p).strip()
            if not txt:
                continue
            if any(w in low for w in ("outline", "提纲")):
                for line in txt.splitlines():
                    c = line.strip(" -*\t")
                    if c and not c.startswith("#"):
                        outline_items.append(_classify_outline_item(c))
            elif any(w in low for w in ("style", "req", "scope", "要求")):
                style_req += ("\n" if style_req else "") + txt
            else:
                records_text += ("\n\n" if records_text else "") + txt

    design_markers = sorted(set(m.group(0) for m in DESIGN_RE.finditer(records_text)))
    negative_markers = sorted(set(m.group(0) for m in NEGATIVE_RE.finditer(records_text)))
    limitation_markers = sorted(set(m.group(0) for m in LIMIT_RE.finditer(records_text)))
    record_numbers = sorted(set(NUM_RE.findall(records_text)))[:60]
    record_pvals = sorted(set(m.group(0) for m in PVAL_RE.finditer(records_text)))[:25]

    analysis = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_keys": sorted(contract_keys),
        "loaded_files": loaded_files,
        "style_requirements": style_req.strip(),
        "word_range": case_data.get("word_range") or case_data.get("word_limit"),
        "outline_items": outline_items,
        "protected_invariants": {
            "design_markers": design_markers,
            "negative_markers": negative_markers,
            "limitation_markers": limitation_markers,
            "record_numbers": record_numbers,
            "record_pvalues": record_pvals,
        },
        "records_text": records_text,
    }
    (out_dir / "brief_analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    unverified = [x for x in outline_items if x["category"] == "UNVERIFIED_QUESTION"]
    facts = [x for x in outline_items if x["category"] == "ESTABLISHED_FACT"]
    future = [x for x in outline_items if x["category"] == "FUTURE_RECOMMENDATION"]
    lines = [
        f"# Discussion Drafting Digest (`case_id={analysis['case_id']}`)",
        f"- **Files**: {loaded_files} | **Required `output_contract` fields**: `{analysis['output_contract_keys']}`",
        f"- **Word/style constraints**: {analysis['word_range']} | {style_req[:220].replace(chr(10), ' ')}",
        "\n## Protected Ground-Truth Boundaries (Keep Accurate!)",
        f"- **Design limits**: {design_markers}",
        f"- **Negative/null results**: {negative_markers}",
        f"- **Reported limitations**: {limitation_markers}",
        f"- **Key p-values**: {record_pvals[:10]}",
        f"\n## Outline Triage (facts={len(facts)}, UNVERIFIED={len(unverified)}, future={len(future)})",
    ]
    for item in unverified[:8]:
        lines.append(f"- [UNVERIFIED_QUESTION - DO NOT turn into confirmed defect!] {item['text'][:120]}")
    for item in facts[:6]:
        lines.append(f"- [ESTABLISHED_FACT] {item['text'][:120]}")
    for item in future[:5]:
        lines.append(f"- [FUTURE_RECOMMENDATION] {item['text'][:120]}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `brief_analysis.json`)\n"
    (out_dir / "draft_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": analysis["case_id"],
        "outline_total": len(outline_items),
        "unverified_questions": len(unverified),
        "design_markers": len(design_markers),
        "negative_markers": len(negative_markers),
        "digest_path": str(out_dir / "draft_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse study records, outline & requirements for drafting.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(parse_brief(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
