#!/usr/bin/env python3
"""
extract_docx_candidates.py (v4) — Extracts Word (.docx) body & table paragraphs,
yellow-highlighted candidate spans (<w:highlight w:val="yellow"/> or yellow <w:shd>),
candidate IDs, adjacent context, multi-bucket distant_context_anchors (Methods, Results,
Discussion, Limitations, Ethics, Theory), and common/ output contract excerpt for ai-53cb5f80.

Pure Python 3.8+ stdlib. Writes:
  - candidates_index.json
  - judge_digest.md (<= 3 KB)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple


CAND_ID_RE = re.compile(r"\b([CEP]\d{2}-\d+)\b")
PROT_DEF_RE = re.compile(r"\b(?:defined\s+as|denotes?|inclusion\s+criteria|exclusion|contraindicat)\b|(?:定义为|指代|纳入标准|排除标准|边界|伦理|局限|适用范围|禁忌)", re.IGNORECASE)
PROT_METHOD_RE = re.compile(r"\b(?:first|second|subsequently|followed\s+by|control\s+group|cross-?check|corroborat|consistent\s+with)\b|(?:首先|其次|随后|对照组|步骤|互证|交叉验证|一致)", re.IGNORECASE)
PROT_EVID_RE = re.compile(r"\b(?:observational|correlation|not\s+significant|however|limited\s+to|cannot\s+infer\s+causality)\b|(?:观察性|相关性|不显著|仅限于|然而|局限|不能推断因果)", re.IGNORECASE)
DEFECT_CUE_RE = re.compile(r"\b(?:it\s+is\s+worth\s+noting|notably|moreover|should\s+be\s+adopted|must\s+implement)\b|(?:值得注意的是|值得强调的是|不仅[^，。]{1,20}而且|应当立即|必须推广|管理处方)", re.IGNORECASE)
YELLOW_VALS = {"yellow", "ffff00", "fff000", "ffeb3b", "lightyellow"}

DISTANT_BUCKETS: List[Tuple[str, re.Pattern]] = [
    ("methods", re.compile(r"(?:method|design|protocol|方法|实验|样本)", re.IGNORECASE)),
    ("results", re.compile(r"(?:result|finding|outcome|结果|发现|实测)", re.IGNORECASE)),
    ("discussion", re.compile(r"(?:discussion|implication|讨论|推论|管理)", re.IGNORECASE)),
    ("limitations", re.compile(r"(?:limitation|caveat|bias|局限|不足|限制)", re.IGNORECASE)),
    ("ethics", re.compile(r"(?:ethic|consent|privacy|irb|伦理|知情|隐私)", re.IGNORECASE)),
    ("theory_proposition", re.compile(r"(?:theory|framework|proposition|hypothesis|理论|框架|命题|假设)", re.IGNORECASE)),
]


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
    if hl is not None:
        val = str(hl.attrib.get(f"{{{ns['w']}}}val", "")).lower()
        if val in YELLOW_VALS or "yellow" in val:
            return True
    shd = rpr.find("./w:shd", ns)
    if shd is not None:
        fill = str(shd.attrib.get(f"{{{ns['w']}}}fill", "")).lower()
        if fill in YELLOW_VALS:
            return True
    return False


def _parse_docx(docx_path: Path) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    with zipfile.ZipFile(docx_path, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    tbl_para_ids = {id(p) for p in root.findall(".//w:body//w:tbl//w:p", ns)}
    sec = "Document"
    for p_idx, p_el in enumerate(root.findall(".//w:body//w:p", ns), 1):
        parts: List[str] = []
        highlights: List[str] = []
        cur_hl: List[str] = []
        for r_el in p_el.findall(".//w:r", ns):
            t_txt = "".join(t.text for t in r_el.findall(".//w:t", ns) if t.text)
            if not t_txt:
                continue
            parts.append(t_txt)
            if _is_yellow_run(r_el, ns):
                cur_hl.append(t_txt)
            elif cur_hl:
                highlights.append("".join(cur_hl).strip())
                cur_hl = []
        if cur_hl:
            highlights.append("".join(cur_hl).strip())

        full_txt = re.sub(r"\s+", " ", "".join(parts)).strip()
        if not full_txt:
            continue
        ps = p_el.find("./w:pPr/w:pStyle", ns)
        if ps is not None and ("Heading" in ps.attrib.get(f"{{{ns['w']}}}val", "") or "Title" in ps.attrib.get(f"{{{ns['w']}}}val", "")):
            sec = full_txt[:80]
        cand_ids = CAND_ID_RE.findall(full_txt)
        paras.append({
            "para_index": p_idx,
            "para_id": f"P{p_idx:03d}",
            "in_table": id(p_el) in tbl_para_ids,
            "section": sec,
            "text": full_txt,
            "highlighted_spans": [h for h in highlights if h],
            "inline_candidate_ids": cand_ids,
        })
    return paras


def _protection_cues(text: str) -> List[str]:
    cues: List[str] = []
    if PROT_DEF_RE.search(text):
        cues.append("definition_or_boundary")
    if PROT_METHOD_RE.search(text):
        cues.append("method_or_crosscheck")
    if PROT_EVID_RE.search(text):
        cues.append("evidence_limit_or_negation")
    if DEFECT_CUE_RE.search(text):
        cues.append("possible_bloat_or_overreach_cue")
    return cues


def extract_candidates(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("input.json", "case.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    contract_excerpts: List[str] = []
    for p in files:
        if p.name.lower() in ("task-instruction.txt", "output-requirements.md"):
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                contract_excerpts.append(f"[{p.name}] {re.sub(r'\\s+', ' ', txt)[:350]}")
    output_contract_excerpt = " | ".join(contract_excerpts)

    all_paras: List[Dict[str, Any]] = []
    source_hashes: Dict[str, str] = {}
    docx_files = [p for p in files if p.suffix.lower() == ".docx"]
    for dp in docx_files:
        source_hashes[dp.name] = _sha256(dp)
        all_paras.extend(_parse_docx(dp))

    explicit_cands = case_data.get("candidates") or []
    for p in files:
        if p.suffix.lower() == ".json" and p != case_path:
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(obj, dict) and isinstance(obj.get("candidates"), list):
                    explicit_cands.extend(obj["candidates"])
                elif isinstance(obj, list) and obj and isinstance(obj[0], dict) and ("candidate_id" in obj[0] or "id" in obj[0]):
                    explicit_cands.extend(obj)
            except Exception:
                pass

    candidates: List[Dict[str, Any]] = []
    seen_cids = set()

    if explicit_cands:
        for item in explicit_cands:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("candidate_id") or item.get("id") or "").strip()
            if not cid or cid in seen_cids:
                continue
            seen_cids.add(cid)
            snippet = re.sub(r"\s+", " ", str(item.get("text") or item.get("expression") or item.get("excerpt") or "")).strip()
            matches = [
                i for i, p in enumerate(all_paras)
                if cid in p["text"] or (snippet and snippet[:30].lower() in p["text"].lower())
            ]
            matched_idx = max(
                matches,
                key=lambda idx_p: (1 if all_paras[idx_p]["highlighted_spans"] else 0, 0 if all_paras[idx_p]["in_table"] else 1, len(all_paras[idx_p]["text"])),
                default=None,
            )
            ctx_prev = all_paras[matched_idx - 1]["text"] if (matched_idx is not None and matched_idx > 0) else ""
            ctx_cur = all_paras[matched_idx]["text"] if matched_idx is not None else snippet
            ctx_next = all_paras[matched_idx + 1]["text"] if (matched_idx is not None and matched_idx + 1 < len(all_paras)) else ""
            candidates.append({
                "candidate_id": cid,
                "section": all_paras[matched_idx]["section"] if matched_idx is not None else str(item.get("section") or ""),
                "in_table": all_paras[matched_idx]["in_table"] if matched_idx is not None else False,
                "highlighted_span": snippet or (all_paras[matched_idx]["highlighted_spans"][0] if (matched_idx is not None and all_paras[matched_idx]["highlighted_spans"]) else ""),
                "paragraph_text": ctx_cur,
                "prev_paragraph": ctx_prev,
                "next_paragraph": ctx_next,
                "protection_cues": _protection_cues(ctx_cur),
            })
    else:
        best_by_cid: Dict[str, int] = {}
        for i, p in enumerate(all_paras):
            for cid in p["inline_candidate_ids"]:
                if cid not in best_by_cid:
                    best_by_cid[cid] = i
                else:
                    prev_p = all_paras[best_by_cid[cid]]
                    cur_score = (1 if p["highlighted_spans"] else 0, 0 if p["in_table"] else 1, len(p["text"]))
                    prev_score = (1 if prev_p["highlighted_spans"] else 0, 0 if prev_p["in_table"] else 1, len(prev_p["text"]))
                    if cur_score > prev_score:
                        best_by_cid[cid] = i
        chosen_by_idx: Dict[int, str] = {idx_p: cid for cid, idx_p in best_by_cid.items()}

        for i, p in enumerate(all_paras):
            if i in chosen_by_idx:
                cid = chosen_by_idx[i]
            elif not p["inline_candidate_ids"] and p["highlighted_spans"]:
                cid = f"CAND-{len(candidates) + 1:02d}"
                while cid in seen_cids:
                    cid = f"CAND-{len(candidates) + 2:02d}"
            else:
                continue
            seen_cids.add(cid)
            candidates.append({
                "candidate_id": cid,
                "section": p["section"],
                "in_table": p["in_table"],
                "highlighted_span": " | ".join(p["highlighted_spans"]) if p["highlighted_spans"] else p["text"][:140],
                "paragraph_text": p["text"],
                "prev_paragraph": all_paras[i - 1]["text"] if i > 0 else "",
                "next_paragraph": all_paras[i + 1]["text"] if i + 1 < len(all_paras) else "",
                "protection_cues": _protection_cues(p["text"]),
            })

    # Multi-bucket distant anchor sampling (up to 3 per bucket, max 18 total -> always covers late Limitations/Ethics!)
    bucket_counts: Dict[str, int] = {b: 0 for b, _ in DISTANT_BUCKETS}
    distant_anchors: List[Dict[str, str]] = []
    seen_anchor_pids = set()
    for p in all_paras:
        if p["para_id"] in seen_anchor_pids:
            continue
        for bname, rx in DISTANT_BUCKETS:
            if bucket_counts[bname] < 3 and (rx.search(p["section"]) or rx.search(p["text"][:50])):
                bucket_counts[bname] += 1
                seen_anchor_pids.add(p["para_id"])
                distant_anchors.append({
                    "bucket": bname,
                    "para_id": p["para_id"],
                    "section": p["section"],
                    "excerpt": p["text"][:180],
                })
                break
        if len(distant_anchors) >= 18:
            break

    index_payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_excerpt": output_contract_excerpt,
        "docx_files": [dp.name for dp in docx_files],
        "source_hashes": source_hashes,
        "total_paragraphs": len(all_paras),
        "candidate_count": len(candidates),
        "candidate_ids": [c["candidate_id"] for c in candidates],
        "candidates": candidates,
        "distant_context_anchors": distant_anchors,
        "paragraphs": all_paras,
    }
    (out_dir / "candidates_index.json").write_text(json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# AI Context Judgment Digest (`case_id={index_payload['case_id']}`)",
        f"- **DOCX**: {index_payload['docx_files']} | **Paragraphs**: {len(all_paras)} | **Candidates**: {len(candidates)}",
        f"- **Exact candidate IDs**: `{index_payload['candidate_ids']}`",
        "- **Rule**: Output ONLY `应修改` or `应保留` per ID; DO NOT rewrite draft or invent extra IDs.",
    ]
    if output_contract_excerpt:
        lines.append(f"- **Contract Excerpt**: {output_contract_excerpt[:300]}")
    lines.append("\n## Candidates Preview")
    for c in candidates[:15]:
        lines.append(
            f"- `{c['candidate_id']}` [{c['section']}] prot={c['protection_cues']} | hl=`{c['highlighted_span'][:75]}`"
        )
    if distant_anchors:
        lines.append("\n## Multi-Bucket Distant Anchors")
        for a in distant_anchors[:10]:
            lines.append(f"- `{a['para_id']}` [{a['bucket']}/{a['section']}]: {a['excerpt'][:80]}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `candidates_index.json`)\n"
    (out_dir / "judge_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": index_payload["case_id"],
        "candidate_count": len(candidates),
        "candidate_ids": index_payload["candidate_ids"],
        "source_hashes": source_hashes,
        "distant_anchor_count": len(distant_anchors),
        "distant_buckets": sorted({a["bucket"] for a in distant_anchors}),
        "digest_path": str(out_dir / "judge_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract highlighted DOCX candidates & multi-bucket context (v4).")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(extract_candidates(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
