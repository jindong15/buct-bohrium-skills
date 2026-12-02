#!/usr/bin/env python3
"""
bilingual_toolkit.py — Bidirectional EN<->ZH academic translation segmenter,
terminology harvester, compact digest generator, bilingual exporter, and
deterministic fidelity + Harbor output_contract auditor for Writing 12.

100% Python 3.8+ stdlib (optional pymupdf/pypdf for PDF input).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ACRONYM_DEF_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{3,65}?)\s*[（(]([A-Z][A-Za-z0-9\-]{1,12})[)）]")
CORE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d+(?:\.\d+)?(?![A-Za-z0-9_])")
CITE_RE = re.compile(r"\\cite[a-z]*\{[^}]+\}|\[@[A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*\]|\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq(?:uation)?\.?|Scheme|Section|Sec\.?|图|表|式)\s*[A-Za-z]?\d+(?:[.\-]\d+)?[A-Za-z]?", re.IGNORECASE)
MATH_RE = re.compile(r"\$[^$\n]{1,120}\$")

EN_NEG_RE = re.compile(r"\b(?:not|never|no\s+significant|no\s+obvious|cannot|without|neither|nor|fail(?:s|ed)?\s+to|unlikely|unable\s+to|lack(?:s|ed)?|no\s+evidence)\b", re.IGNORECASE)
ZH_NEG_RE = re.compile(r"(?:不|未|无|没|非|并未|不再|无法|未能|缺乏|显著差异不存在|不太可能|排除了|没有)")
EN_HEDGE_RE = re.compile(r"\b(?:may|might|could|suggest(?:s|ed)?|indicate(?:s|ed)?|potential(?:ly)?|likely|approximately|appear(?:s|ed)?|associated\s+with|correlat(?:es?|ed)\s+with)\b", re.IGNORECASE)
ZH_HEDGE_RE = re.compile(r"(?:可能|或许|提示|有望|潜在|大约|约|似乎|倾向于|相关|关联|在一定程度上)")
OVERCLAIM_ZH_RE = re.compile(r"(?:绝对证明|完全证实|必然导致|百分之百|毫无疑问证明)")
OVERCLAIM_EN_RE = re.compile(r"\b(?:conclusively\s+proves?|definitely\s+causes?|undoubtedly\s+proves?|guarantees?|always\s+causes?)\b", re.IGNORECASE)


def _detect_direction(text: str) -> str:
    zh = len(CJK_RE.findall(text))
    en = len(re.findall(r"[A-Za-z]", text))
    if zh > en * 0.25 and zh > 30:
        return "zh2en"
    return "en2zh"


def _extract_protected(text: str) -> Dict[str, List[str]]:
    return {
        "numbers": sorted(set(CORE_NUM_RE.findall(text)))[:60],
        "citations": sorted(set(CITE_RE.findall(text)))[:40],
        "refs": sorted(set(FIG_TAB_RE.findall(text)))[:40],
        "math": sorted(set(MATH_RE.findall(text)))[:30],
    }


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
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
    return keys


def _read_pdf_segments(pdf_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    segs: List[Dict[str, Any]] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        if doc.needs_pass:
            doc.close()
            return [], [f"Encrypted PDF cannot be read without password: {pdf_path.name}"]
        idx = 0
        for pno in range(len(doc)):
            page = doc[pno]
            blocks = sorted(page.get_text("blocks"), key=lambda b: (round(b[1] / 12), b[0]))
            page_chars = 0
            for b in blocks:
                if len(b) >= 5 and isinstance(b[4], str):
                    txt = re.sub(r"\s+", " ", b[4]).strip()
                    if len(txt) < 4:
                        continue
                    page_chars += len(txt)
                    idx += 1
                    segs.append({
                        "para_id": f"P{idx:04d}",
                        "section": "body",
                        "location": {"file": pdf_path.name, "page": pno + 1},
                        "source_text": txt,
                        "protected": _extract_protected(txt),
                    })
            if page_chars < 30:
                warnings.append(f"Page {pno + 1} of {pdf_path.name} has low text density ({page_chars} chars); likely scanned.")
        doc.close()
        return segs, warnings

    if importlib.util.find_spec("pypdf") is not None:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(pdf_path))
        idx = 0
        for pno, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            for chunk in re.split(r"\n\s*\n", raw):
                txt = re.sub(r"\s+", " ", chunk).strip()
                if len(txt) < 4:
                    continue
                idx += 1
                segs.append({
                    "para_id": f"P{idx:04d}",
                    "section": "body",
                    "location": {"file": pdf_path.name, "page": pno},
                    "source_text": txt,
                    "protected": _extract_protected(txt),
                })
        return segs, warnings

    warnings.append(f"No PDF backend (pymupdf/pypdf) installed for {pdf_path.name}.")
    return [], warnings


def _read_json_segments(json_path: Path) -> List[Dict[str, Any]]:
    data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
    segs: List[Dict[str, Any]] = []
    idx = 0

    def add(txt: str, sec: str, pid: Optional[str] = None) -> None:
        nonlocal idx
        clean = txt.strip()
        if len(clean) < 3:
            return
        idx += 1
        segs.append({
            "para_id": str(pid or f"P{idx:04d}"),
            "section": sec,
            "location": {"file": json_path.name, "paragraph_id": str(pid or f"P{idx:04d}")},
            "source_text": clean,
            "protected": _extract_protected(clean),
        })

    if isinstance(data, dict):
        if isinstance(data.get("title"), str):
            add(data["title"], "Title", "title")
        if isinstance(data.get("abstract"), str):
            add(data["abstract"], "Abstract", "abstract")
        for key in ("paragraphs", "segments", "blocks"):
            if isinstance(data.get(key), list):
                for item in data[key]:
                    if isinstance(item, str):
                        add(item, "body")
                    elif isinstance(item, dict):
                        t = item.get("text") or item.get("source_text") or item.get("content") or ""
                        add(str(t), str(item.get("section") or "body"), item.get("paragraph_id") or item.get("para_id") or item.get("id"))
        if isinstance(data.get("sections"), list):
            for s in data["sections"]:
                if not isinstance(s, dict):
                    continue
                stitle = str(s.get("title") or s.get("heading") or "section")
                if isinstance(s.get("paragraphs"), list):
                    for p in s["paragraphs"]:
                        if isinstance(p, str):
                            add(p, stitle)
                        elif isinstance(p, dict):
                            add(str(p.get("text") or p.get("content") or ""), stitle, p.get("paragraph_id") or p.get("id"))
                elif isinstance(s.get("text"), str):
                    add(s["text"], stitle, s.get("id"))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                add(item, "body")
            elif isinstance(item, dict):
                add(str(item.get("text") or item.get("source_text") or ""), str(item.get("section") or "body"), item.get("paragraph_id") or item.get("id"))
    return segs


def _read_text_segments(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    segs: List[Dict[str, Any]] = []
    cur_sec = "Document"
    idx = 0
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        clean = block.strip()
        if not clean:
            continue
        if clean.startswith("#"):
            cur_sec = clean.lstrip("#").strip()
        idx += 1
        segs.append({
            "para_id": f"P{idx:04d}",
            "section": cur_sec,
            "location": {"file": path.name, "paragraph_index": idx},
            "source_text": clean,
            "protected": _extract_protected(clean),
        })
    return segs


def _harvest_glossary(segments: List[Dict[str, Any]], input_dir: Path) -> List[Dict[str, Any]]:
    acr_defs: Dict[str, Dict[str, Any]] = {}
    cap_phrases: Counter = Counter()
    all_text = "\n".join(s["source_text"] for s in segments)

    # Check if /input provides a glossary.json or terms inside case.json
    supplied: List[Dict[str, Any]] = []
    for gp in sorted(input_dir.rglob("glossary*.json")):
        try:
            gd = json.loads(gp.read_text(encoding="utf-8", errors="replace"))
            items = gd if isinstance(gd, list) else (gd.get("entries") or gd.get("terms") or [])
            for it in items:
                if isinstance(it, dict) and (it.get("source_term") or it.get("en")):
                    supplied.append({
                        "source_term": str(it.get("source_term") or it.get("en") or ""),
                        "target_term": str(it.get("target_term") or it.get("zh") or ""),
                        "acronym": it.get("acronym"),
                        "do_not_translate": bool(it.get("do_not_translate", False)),
                        "source": "input_provided",
                    })
        except Exception:
            pass

    for s in segments:
        txt = s["source_text"]
        for m in ACRONYM_DEF_RE.finditer(txt):
            full_term = re.sub(r"\s+", " ", m.group(1)).strip(" ,;:-")
            acr = m.group(2).strip()
            if 2 <= len(full_term.split()) <= 8 and acr not in acr_defs:
                occ = len(re.findall(rf"\b{re.escape(acr)}\b", all_text))
                acr_defs[acr] = {
                    "source_term": full_term,
                    "acronym": acr,
                    "first_seen_para": s["para_id"],
                    "frequency": occ,
                    "target_term": "",
                    "do_not_translate": False,
                    "source": "auto_harvested",
                }
        for m in re.finditer(r"\b[A-Za-z]+-[A-Za-z][A-Za-z0-9\-]{2,}\b", txt):
            tok = m.group(0)
            if not tok[0].isdigit():
                cap_phrases[tok.lower()] += 1

    entries = supplied + sorted(acr_defs.values(), key=lambda x: (-x["frequency"], x["acronym"] or ""))
    seen_terms = {e["source_term"].lower() for e in entries}
    for term, freq in cap_phrases.most_common(20):
        if freq >= 2 and term not in seen_terms:
            entries.append({
                "source_term": term,
                "acronym": None,
                "first_seen_para": None,
                "frequency": freq,
                "target_term": "",
                "do_not_translate": False,
                "source": "auto_harvested",
            })
    return entries


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    segments: List[Dict[str, Any]] = []
    warnings: List[str] = []
    source_files: List[str] = []

    material_jsons = [p for p in files if p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "corpus-manifest.json") and not p.name.lower().startswith("glossary")]
    md_txts = [p for p in files if p.suffix.lower() in (".md", ".txt", ".tex") and p.name.lower() != "task.md"]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]

    for jp in material_jsons:
        s = _read_json_segments(jp)
        if s:
            segments.extend(s)
            source_files.append(str(jp.relative_to(input_dir)))
    if not segments:
        for tp in md_txts:
            s = _read_text_segments(tp)
            if s:
                segments.extend(s)
                source_files.append(str(tp.relative_to(input_dir)))
    if not segments:
        for pp in pdfs:
            s, w = _read_pdf_segments(pp)
            segments.extend(s)
            warnings.extend(w)
            source_files.append(str(pp.relative_to(input_dir)))

    all_txt = "\n".join(s["source_text"] for s in segments)
    direction = _detect_direction(all_txt)
    glossary_draft = _harvest_glossary(segments, input_dir)
    contract_keys = sorted(_extract_contract_keys(case_data))

    seg_payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "detected_direction": direction,
        "contract_keys_hint": contract_keys,
        "source_files": source_files,
        "segment_count": len(segments),
        "warnings": warnings,
        "segments": segments,
    }
    gloss_payload = {
        "case_id": seg_payload["case_id"],
        "entry_count": len(glossary_draft),
        "entries": glossary_draft,
    }
    (out_dir / "segments.json").write_text(json.dumps(seg_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "glossary_draft.json").write_text(json.dumps(gloss_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact context-saving digest
    d_lines = [
        "# Bilingual Writing & Translation Digest",
        f"- **Case ID**: `{seg_payload['case_id']}` | **Direction**: `{direction}` | **Segments**: {len(segments)}",
        f"- **Files**: `{source_files}` | **Required `output_contract` keys**: `{contract_keys}`",
    ]
    if warnings:
        d_lines.append(f"- **Warnings**: {warnings}")
    d_lines.append(f"\n## Glossary Candidates ({len(glossary_draft)} terms)")
    for g in glossary_draft[:25]:
        d_lines.append(f"- `{g['source_term']}` ({g.get('acronym') or '-'}) -> target: `{g.get('target_term') or '[LOCK BEFORE TRANSLATING]'}` [{g.get('source')}]")
    d_lines.append("\n## Segment Skeleton")
    for s in segments[:30]:
        d_lines.append(f"- `{s['para_id']}` ({s['section']}): {s['source_text'][:100]}{'...' if len(s['source_text']) > 100 else ''}")
    if len(segments) > 30:
        d_lines.append(f"- ... ({len(segments) - 30} more segments in `segments.json`)")
    (out_dir / "inspect_digest.md").write_text("\n".join(d_lines) + "\n", encoding="utf-8")

    return {
        "direction": direction,
        "segment_count": len(segments),
        "glossary_candidates": len(glossary_draft),
        "digest_path": str(out_dir / "inspect_digest.md"),
    }


def _numeric_equivalent_present(num_str: str, src_text: str, trn_text: str, trn_nums: Set[str]) -> bool:
    if num_str in trn_nums:
        return True
    # Allow comma-formatted equivalence: 10000 <-> 10,000 and CN magnitude shifts (1.5万 <-> 15,000 / 15000)
    trn_flat = trn_text.replace(",", "")
    if re.search(rf"(?<![0-9.]){re.escape(num_str)}(?![0-9.])", trn_flat):
        return True
    try:
        val = float(num_str)
    except ValueError:
        return False
    # Check CN -> EN magnitude conversions when source mentions 万 (x1e4) or 亿 (x1e8)
    for unit_ch, mult in (("万", 1e4), ("亿", 1e8)):
        if re.search(rf"{re.escape(num_str)}\s*{unit_ch}", src_text):
            scaled = val * mult
            cand = str(int(scaled)) if scaled.is_integer() else str(scaled)
            if cand in trn_flat:
                return True
            if unit_ch == "亿" and str(int(val * 100)) if (val * 100).is_integer() else "" in trn_flat:
                return True
    # Check EN -> CN magnitude conversions (e.g., 20,000 -> 2万)
    if val >= 10000 and val % 1000 == 0:
        wan = val / 10000.0
        wan_s = str(int(wan)) if wan.is_integer() else f"{wan:g}"
        if f"{wan_s}万" in trn_flat or f"{wan_s} 万" in trn_flat:
            return True
    return False


def verify_all(
    segments_path: Path,
    translation_path: Path,
    glossary_path: Optional[Path],
    result_path: Optional[Path],
    case_path: Optional[Path],
    export_md: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    src_data = json.loads(segments_path.read_text(encoding="utf-8"))
    trn_data = json.loads(translation_path.read_text(encoding="utf-8"))
    gloss_entries: List[Dict[str, Any]] = []
    if glossary_path and glossary_path.is_file():
        g = json.loads(glossary_path.read_text(encoding="utf-8"))
        gloss_entries = g.get("entries") if isinstance(g, dict) else (g if isinstance(g, list) else [])

    src_segs = src_data.get("segments") or []
    trn_segs = trn_data.get("segments") if isinstance(trn_data, dict) else (trn_data if isinstance(trn_data, list) else [])

    src_by_id = {s["para_id"]: s for s in src_segs}
    trn_by_id: Dict[str, Dict[str, Any]] = {}
    for t in trn_segs:
        pid = t.get("para_id")
        if not pid:
            errors.append("Translation segment missing 'para_id'")
            continue
        if pid in trn_by_id:
            errors.append(f"Duplicate translated para_id: '{pid}'")
        trn_by_id[pid] = t

    missing_pids = [pid for pid in src_by_id if pid not in trn_by_id]
    if missing_pids:
        errors.append(f"Missing translations for {len(missing_pids)} source paragraph(s): {missing_pids[:10]}")

    checked_pairs = 0
    num_mismatches = 0
    glossary_violations = 0
    negation_warnings = 0

    md_lines: List[str] = [
        "# Aligned Bilingual Manuscript",
        "",
        "| Para ID | Section | Source | Translation |",
        "|---|---|---|---|",
    ]

    for pid, s in src_segs and [(x["para_id"], x) for x in src_segs]:
        t = trn_by_id.get(pid)
        if not t:
            continue
        checked_pairs += 1
        s_txt = str(s.get("source_text") or "")
        t_txt = str(t.get("translated_text") or "").strip()
        if not t_txt:
            errors.append(f"[{pid}] Empty translated_text")
            continue

        esc = lambda v: v.replace("|", "\\|").replace("\n", " ")
        md_lines.append(f"| {pid} | {esc(str(s.get('section') or ''))} | {esc(s_txt)} | {esc(t_txt)} |")

        # 1. Numeric preservation (with scale awareness 万/亿 <-> 10,000)
        src_nums = set(CORE_NUM_RE.findall(s_txt))
        trn_nums = set(CORE_NUM_RE.findall(t_txt))
        dropped_nums = sorted(n for n in src_nums if not _numeric_equivalent_present(n, s_txt, t_txt, trn_nums))
        if dropped_nums:
            num_mismatches += 1
            errors.append(f"[{pid}] Dropped or altered number(s): {dropped_nums}")

        # 2. Citation & Figure/Table/Math preservation
        src_cites = set(CITE_RE.findall(s_txt))
        trn_cites = set(CITE_RE.findall(t_txt))
        dropped_cites = sorted(c for c in src_cites if c not in trn_cites)
        if dropped_cites:
            errors.append(f"[{pid}] Dropped or altered citation marker(s): {dropped_cites}")

        src_math = set(MATH_RE.findall(s_txt))
        trn_math = set(MATH_RE.findall(t_txt))
        dropped_math = sorted(m for m in src_math if m not in trn_math)
        if dropped_math:
            errors.append(f"[{pid}] Dropped or altered inline math: {dropped_math}")

        # 3. Glossary consistency
        s_low = s_txt.lower()
        t_low = t_txt.lower()
        for ge in gloss_entries:
            st = str(ge.get("source_term") or "").strip()
            tt = str(ge.get("target_term") or "").strip()
            acr = str(ge.get("acronym") or "").strip()
            if not st or not tt:
                continue
            in_src = (st.lower() in s_low) or (acr and re.search(rf"\b{re.escape(acr)}\b", s_txt))
            if in_src:
                if (tt.lower() not in t_low) and (not acr or acr not in t_txt):
                    glossary_violations += 1
                    errors.append(f"[{pid}] Glossary drift: '{st}' ({acr or 'no acr'}) missing '{tt}' in translation.")

        # 4. Bidirectional negation & hedge fidelity (EN->ZH and ZH->EN)
        if EN_NEG_RE.search(s_txt) and not (ZH_NEG_RE.search(t_txt) or EN_NEG_RE.search(t_txt)):
            negation_warnings += 1
            warnings.append(f"[{pid}] Negation polarity check: EN negation present in source, none detected in translation.")
        elif ZH_NEG_RE.search(s_txt) and not (EN_NEG_RE.search(t_txt) or ZH_NEG_RE.search(t_txt)):
            negation_warnings += 1
            warnings.append(f"[{pid}] Negation polarity check: ZH negation present in source, none detected in translation.")

        if (EN_HEDGE_RE.search(s_txt) or ZH_HEDGE_RE.search(s_txt)) and (OVERCLAIM_ZH_RE.search(t_txt) or OVERCLAIM_EN_RE.search(t_txt)):
            errors.append(f"[{pid}] Hedge distortion: hedged source claim rendered with absolute/causal overclaim wording.")

    if export_md:
        export_md.parent.mkdir(parents=True, exist_ok=True)
        export_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 5. Harbor result.json contract check
    contract_keys: Set[str] = set()
    if result_path:
        if not result_path.is_file():
            errors.append(f"result.json not found at {result_path}")
        else:
            res = json.loads(result_path.read_text(encoding="utf-8"))
            case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
            exp_cid = case_data.get("case_id") or case_data.get("id")
            if not res.get("case_id"):
                errors.append("result.json missing 'case_id'")
            elif exp_cid and str(res["case_id"]) != str(exp_cid):
                errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
            contract_keys = _extract_contract_keys(case_data)
            missing_c = sorted(k for k in contract_keys if k not in res)
            if missing_c:
                errors.append(f"result.json missing output_contract fields: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    return {
        "passed": len(errors) == 0,
        "checked_segments": checked_pairs,
        "total_source_segments": len(src_by_id),
        "numeric_mismatch_segments": num_mismatches,
        "glossary_violations": glossary_violations,
        "negation_warnings": negation_warnings,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Bidirectional academic translation & bilingual alignment toolkit.")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--segments", default=None)
    parser.add_argument("--translation", default=None)
    parser.add_argument("--glossary", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--export-md", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out_dir))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    rep = verify_all(
        Path(args.segments),
        Path(args.translation),
        Path(args.glossary) if args.glossary else None,
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.export_md) if args.export_md else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
