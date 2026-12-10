#!/usr/bin/env python3
"""
analyze_defensive_hedging.py — Pre-revision analyzer for redundant defensive hedging
and mandatory scientific boundaries (challenge-44dab433).

Pure Python 3.8+ stdlib; handles JSON, Markdown, TXT, and DOCX inputs.
Outputs:
  - analysis.json: extracted study-record anchors, protected boundary invariants,
    locked/out-of-scope spans, and candidate defensive-hedging hits per paragraph.
  - hedging_digest.md: compact <= 3 KB summary for fast Harbor agent inspection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])")
PVAL_RE = re.compile(r"\bp\s*[<=>≤≥]\s*0?\.\d+\b", re.IGNORECASE)

DESIGN_BOUNDARY_RE = re.compile(
    r"(?:non-?randomized|observational|retrospective|cross-sectional|single-?center|pilot\s+study|small\s+sample|"
    r"unblinded|open-?label|quasi-?experimental|非随机|观察性|回顾性|横断面|单中心|探索性研究|小样本|未设盲)",
    re.IGNORECASE,
)
NEGATIVE_RESULT_RE = re.compile(
    r"(?:no\s+significant(?:\s+difference)?|not\s+statistically\s+significant|did\s+not\s+differ|null\s+result|"
    r"no\s+evidence\s+of|failed\s+to\s+reach\s+significance|无显著差异|未达(?:到)?统计学显著|阴性结果|未见显著改善|无明显相关性)",
    re.IGNORECASE,
)
REPORTED_LIMIT_RE = re.compile(
    r"(?:limitation|missing\s+follow-?up|loss\s+to\s+follow-?up|detection\s+limit|short\s+follow-?up|"
    r"局限(?:性)?|失访|随访时间较短|检出限|缺失值|样本量受限)",
    re.IGNORECASE,
)

STRAWMAN_RE = re.compile(
    r"(?:applicable\s+to\s+all\s+(?:cases|situations|populations)|universal(?:ly)?\s+valid|"
    r"cannot\s+be\s+generalized\s+to\s+every|does\s+not\s+establish\s+universal|"
    r"under\s+all\s+circumstances|适用于所有情况|在任何条件下均成立|放之四海而皆准|"
    r"不能推广到所有(?:人群|场景|病例|情况)|并非适用于全部)",
    re.IGNORECASE,
)
UNGROUNDED_SPECULATION_RE = re.compile(
    r"(?:other\s+unmeasured\s+(?:confounders?|factors?)|unknown\s+confounding|potential\s+hidden\s+biases?|"
    r"unmeasured\s+(?:lifestyle|socioeconomic|genetic|environmental)\s+confounders?|"
    r"cannot\s+rule\s+out\s+(?:numerous|other)\s+unknown|it\s+cannot\s+be\s+ruled\s+out\s+that|"
    r"可能还存在(?:许多|其他)?未(?:测|知|报告)(?:混杂)?因素|可能受到(?:未记录的)?(?:饮食|生活习惯|心理|环境|社会经济)[^，。]{0,15}(?:干扰|影响)|"
    r"可能受到未测量因素的影响|仍不排除诸多未知偏倚|尚不能完全排除|不可避免地存在一定偏差)",
    re.IGNORECASE,
)
TIMID_STACK_RE = re.compile(
    r"(?:must\s+be\s+interpreted\s+with\s+extreme\s+caution|remains\s+entirely\s+uncertain\s+whether|"
    r"may\s+potentially\s+suggest\s+a\s+possible|may\s+possibly\s+suggest|might\s+potentially\s+indicate|"
    r"extremely\s+preliminary\s+and\s+speculative|might\s+merely\s+reflect\s+chance|could\s+simply\s+be\s+an\s+artifact|"
    r"far\s+from\s+conclusive|tentative\s+at\s+best|should\s+be\s+viewed\s+with\s+considerable\s+skepticism|"
    r"merely\s+exploratory|should\s+not\s+be\s+overinterpreted|cannot\s+draw\s+any\s+firm\s+conclusions|"
    r"尽管本研究[^。]{0,40}但仍需(?:高度)?谨慎|尚不足以得出(?:任何)?确切结论|"
    r"尚完全不能确定是否|极度谨慎看待|或许有可能提示某种初步趋势|结果高度存疑|仅供参考|"
    r"仅仅是偶然|可能是假阳性|不具代表性|可能或许|在一定程度上可能略微)",
    re.IGNORECASE,
)
NEUTRAL_FRAMING_RE = re.compile(
    r"(?:remains\s+to\s+be\s+determined\s+whether|warrants?\s+(?:prospective|future)\s+(?:validation|study)|"
    r"future\s+(?:studies|work|trials)\s+(?:should|could|will)\s+(?:evaluate|assess|explore)|"
    r"尚待后续(?:前瞻性)?研究进一步检验|未来可进一步验证|值得在更大样本中验证|后续(?:研究|工作)可进一步)",
    re.IGNORECASE,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paras = []
        for p in root.findall(".//w:body//w:p", ns):
            t = "".join(el.text for el in p.findall(".//w:t", ns) if el.text).strip()
            if t:
                paras.append(t)
        return "\n\n".join(paras)
    except Exception:
        return ""


def _read_text_any(path: Path) -> str:
    sfx = path.suffix.lower()
    if sfx == ".docx":
        return _read_docx_text(path)
    return path.read_text(encoding="utf-8", errors="replace")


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


def _split_paragraphs(text: str) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    for idx, chunk in enumerate(re.split(r"\r?\n\s*\r?\n", text.strip()), start=1):
        c = chunk.strip()
        if c:
            paras.append({"para_id": f"P{idx:02d}", "text": c})
    return paras


def _collect_inputs(input_dir: Path) -> Dict[str, Any]:
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("case.json", "input.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    draft_text = ""
    records_text = ""
    instructions_text = ""
    locked_texts: List[str] = []
    loaded_files: List[str] = []
    source_hashes: Dict[str, str] = {}
    if case_path and case_path.is_file():
        source_hashes[case_path.name] = _sha256(case_path)

    for k in ("draft", "manuscript", "discussion", "draft_text", "manuscript_text", "input_text"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            draft_text += ("\n\n" if draft_text else "") + v.strip()
    for k in ("study_records", "records", "study_record", "evidence_records", "materials_text"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            records_text += ("\n\n" if records_text else "") + v.strip()
        elif isinstance(v, (dict, list)):
            records_text += ("\n\n" if records_text else "") + json.dumps(v, ensure_ascii=False, indent=2)
    for k in ("editing_requirements", "editing_instruction", "instructions", "instruction", "scope"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            instructions_text += ("\n\n" if instructions_text else "") + v.strip()
    if isinstance(case_data.get("locked_sections"), list):
        locked_texts.extend(str(x) for x in case_data["locked_sections"] if str(x).strip())

    non_inst_candidates: List[Tuple[str, str]] = []
    for p in files:
        if p.name.lower() == "case.json":
            continue
        rel = str(p.relative_to(input_dir))
        loaded_files.append(rel)
        source_hashes[rel] = _sha256(p)
        low = p.name.lower()
        if p.name.lower() == "task.md" or any(w in low for w in ("output-contract", "output-requirements", "task-instruction")):
            txt = _read_text_any(p).strip()
            if txt:
                instructions_text += ("\n\n" if instructions_text else "") + txt
            continue
        if p.suffix.lower() == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(obj, dict):
                for dk in ("draft", "manuscript", "discussion", "draft_text"):
                    if isinstance(obj.get(dk), str) and obj[dk].strip():
                        draft_text += ("\n\n" if draft_text else "") + obj[dk].strip()
                for rk in ("study_records", "records", "study_record", "facts"):
                    if isinstance(obj.get(rk), (str, dict, list)):
                        val = obj[rk] if isinstance(obj[rk], str) else json.dumps(obj[rk], ensure_ascii=False, indent=2)
                        records_text += ("\n\n" if records_text else "") + val
                for ik in ("editing_requirements", "instructions", "scope"):
                    if isinstance(obj.get(ik), str) and obj[ik].strip():
                        instructions_text += ("\n\n" if instructions_text else "") + obj[ik].strip()
                if isinstance(obj.get("locked_sections"), list):
                    locked_texts.extend(str(x) for x in obj["locked_sections"] if str(x).strip())
        elif p.suffix.lower() in (".md", ".txt", ".docx"):
            txt = _read_text_any(p).strip()
            if not txt:
                continue
            if any(w in low for w in ("draft", "manuscript", "discussion", "paper", "原稿", "讨论", "正文")):
                draft_text += ("\n\n" if draft_text else "") + txt
            elif any(w in low for w in ("edit", "instruct", "req", "scope", "contract", "编辑", "要求")):
                instructions_text += ("\n\n" if instructions_text else "") + txt
            elif any(w in low for w in ("record", "fact", "data", "protocol", "note", "study_record", "记录", "材料")):
                records_text += ("\n\n" if records_text else "") + txt
            else:
                non_inst_candidates.append((rel, txt))
                draft_text += ("\n\n" if draft_text else "") + txt

    if not draft_text.strip() and non_inst_candidates:
        draft_text = max(non_inst_candidates, key=lambda x: len(x[1]))[1]

    return {
        "case_data": case_data,
        "loaded_files": loaded_files,
        "source_hashes": source_hashes,
        "draft_text": draft_text,
        "records_text": records_text,
        "instructions_text": instructions_text,
        "locked_texts": locked_texts,
    }


def analyze(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle = _collect_inputs(input_dir)
    case_data = bundle["case_data"]
    case_id = case_data.get("case_id") or case_data.get("id") or ""
    deliverable_mode = "DW02" if (case_data.get("output_contract") or "dw02" in str(case_id).lower()) else "DW01"

    draft_text = bundle["draft_text"]
    records_text = bundle["records_text"]
    combined_truth = f"{records_text}\n{draft_text}"

    # Extract protected invariants present in study records (or draft when no separate records)
    anchor_src = records_text if records_text.strip() else draft_text
    protected_numbers = sorted(set(NUM_RE.findall(anchor_src)))[:80]
    protected_pvals = sorted(set(m.group(0) for m in PVAL_RE.finditer(anchor_src)))[:30]
    design_markers = sorted(set(m.group(0) for m in DESIGN_BOUNDARY_RE.finditer(anchor_src)))
    negative_markers = sorted(set(m.group(0) for m in NEGATIVE_RESULT_RE.finditer(anchor_src)))
    limitation_markers = sorted(set(m.group(0) for m in REPORTED_LIMIT_RE.finditer(anchor_src)))

    # Detect candidates per paragraph
    paras = _split_paragraphs(draft_text)
    candidates: List[Dict[str, Any]] = []
    rec_low = records_text.lower()

    for p in paras:
        txt = p["text"]
        hits: List[Dict[str, Any]] = []
        has_boundary = bool(
            DESIGN_BOUNDARY_RE.search(txt) or NEGATIVE_RESULT_RE.search(txt) or REPORTED_LIMIT_RE.search(txt)
        )
        for kind, rx in (
            ("strawman_overclaim_retract", STRAWMAN_RE),
            ("ungrounded_confounder", UNGROUNDED_SPECULATION_RE),
            ("stacked_timid_boilerplate", TIMID_STACK_RE),
        ):
            for m in rx.finditer(txt):
                phrase = m.group(0)
                in_records = phrase.lower() in rec_low if rec_low else False
                hits.append({
                    "kind": kind,
                    "matched_phrase": phrase,
                    "also_in_study_records": in_records,
                    "paragraph_has_protected_boundary": has_boundary,
                    "recommended_action": "keep_if_record_backed" if in_records else ("surgical_trim_keep_boundary" if has_boundary else "remove_or_ground"),
                })
        if hits or has_boundary:
            candidates.append({
                "para_id": p["para_id"],
                "has_protected_boundary": has_boundary,
                "hedging_hits": hits,
                "preview": txt[:180],
            })

    neutral_cues = sorted(set(m.group(0) for m in NEUTRAL_FRAMING_RE.finditer(anchor_src)))
    analysis = {
        "case_id": case_id,
        "deliverable_mode": deliverable_mode,
        "output_contract_keys": _extract_contract_keys(case_data),
        "loaded_files": bundle["loaded_files"],
        "source_hashes": bundle["source_hashes"],
        "paragraph_count": len(paras),
        "paragraphs": paras,
        "locked_sections": bundle["locked_texts"],
        "editing_instructions": bundle["instructions_text"],
        "neutral_framing_do_not_over_edit": neutral_cues,
        "protected_invariants": {
            "numbers_in_records": protected_numbers,
            "pvalues_in_records": protected_pvals,
            "design_markers": design_markers,
            "negative_result_markers": negative_markers,
            "reported_limitation_markers": limitation_markers,
            "author_future_suggestions": neutral_cues,
        },
        "candidate_flags": candidates,
        "draft_text": draft_text,
        "records_text": records_text,
    }
    (out_dir / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    hit_count = sum(len(c["hedging_hits"]) for c in candidates)
    lines = [
        f"# Defensive Hedging Analysis Digest (`case_id={case_id}`, mode=`{deliverable_mode}`)",
        f"- **Files**: {bundle['loaded_files']} | **Paragraphs**: {len(paras)} | **Candidate hedge hits**: {hit_count}",
        f"- **Required `output_contract` fields**: `{analysis['output_contract_keys']}`",
        "\n## Mandatory Protected Boundaries (DO NOT DELETE OR WEAKEN)",
        f"- **Design limits**: {design_markers}",
        f"- **Negative/null results**: {negative_markers}",
        f"- **Reported limitations**: {limitation_markers}",
        f"- **Author future suggestions (protected)**: {neutral_cues}",
        f"- **Key p-values**: {protected_pvals[:12]} | **Locked sections**: {len(bundle['locked_texts'])}",
        "\n## Paragraph Scan",
    ]
    for c in candidates[:12]:
        kinds = [h["kind"] for h in c["hedging_hits"]]
        lines.append(f"- `{c['para_id']}` (boundary={c['has_protected_boundary']}): hits={kinds} | \"{c['preview'][:100]}...\"")
    if not hit_count:
        lines.append("- No boilerplate defensive-hedging patterns matched regex; inspect manually and preserve unchanged (`no_op_justified: true`) if manuscript already matches study records.")
    if bundle["instructions_text"]:
        lines.append(f"\n## Editing Instructions Preview\n{bundle['instructions_text'][:450]}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `analysis.json` for full details)\n"
    (out_dir / "hedging_digest.md").write_text(digest, encoding="utf-8")
    return {
        "case_id": case_id,
        "deliverable_mode": deliverable_mode,
        "paragraph_count": len(paras),
        "candidate_hedge_hits": hit_count,
        "protected_design_markers": len(design_markers),
        "protected_negative_markers": len(negative_markers),
        "digest_path": str(out_dir / "hedging_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze defensive hedging and scientific boundaries.")
    parser.add_argument("--input-dir", required=True, help="Input directory (/input)")
    parser.add_argument("--out-dir", required=True, help="Work output directory (/app/work/hedge)")
    args = parser.parse_args()
    summary = analyze(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
