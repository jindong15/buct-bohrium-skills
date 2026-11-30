#!/usr/bin/env python3
"""
verify_translation_fidelity.py — Deterministic bilingual translation back-verifier
and Harbor output_contract auditor for Reading 03 (Literature Translation).

Checks:
  1. 1-to-1 paragraph alignment (0 missing, 0 duplicate, 0 empty translations)
  2. Quantitative & structural token invariance (numbers, citations [N], Fig./Table/Eq. IDs)
  3. Locked glossary consistency across every segment (flags inconsistent target terms)
  4. Negation & hedge preservation check (catches dropped negations in EN<->ZH translation)
  5. Harbor result.json contract check (case_id, output_contract keys, status, sources,
     uncertainty, change_records)
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


CORE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?![A-Za-z0-9_])")
BRACKET_CITE_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]")
EN_NEG_RE = re.compile(r"\b(?:not|never|no\s+significant|cannot|without|neither|nor|failed\s+to|unlikely|no\s+evidence)\b", re.IGNORECASE)
ZH_NEG_RE = re.compile(r"(?:不|未|无|没|非|并未|不再|无法|未能|缺乏|显著差异不存在|不太可能|排除了)")
EN_HEDGE_RE = re.compile(r"\b(?:may|might|could|suggest(?:s|ed)?|indicate(?:s|ed)?|potential(?:ly)?|likely|approximately|appear(?:s|ed)?)\b", re.IGNORECASE)
ZH_HEDGE_RE = re.compile(r"(?:可能|或许|表明|提示|潜在|大约|约|似乎|倾向于|有望|在一定程度上)")
OVERCLAIM_ZH_RE = re.compile(r"(?:绝对证明|完全证实|必然导致|百分之百)")


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        if isinstance(oc.get("properties"), dict):
            keys.update(oc["properties"].keys())
        if isinstance(oc.get("fields"), dict):
            keys.update(oc["fields"].keys())
        elif isinstance(oc.get("fields"), list):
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


def verify_all(
    segments_path: Path,
    translation_path: Path,
    glossary_path: Optional[Path],
    result_path: Optional[Path],
    case_path: Optional[Path],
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
    negation_flags = 0

    for pid, s in src_by_id.items():
        t = trn_by_id.get(pid)
        if not t:
            continue
        checked_pairs += 1
        s_txt = str(s.get("source_text") or "")
        t_txt = str(t.get("translated_text") or "").strip()
        if not t_txt:
            errors.append(f"[{pid}] Empty translated_text")
            continue

        # 1. Numeric preservation check (every distinct numeric literal in source should appear in translation)
        src_nums = set(CORE_NUM_RE.findall(s_txt))
        trn_nums = set(CORE_NUM_RE.findall(t_txt))
        dropped_nums = sorted(n for n in src_nums if n not in trn_nums)
        if dropped_nums:
            num_mismatches += 1
            errors.append(f"[{pid}] Dropped or altered number(s) in translation: {dropped_nums}")

        # 2. Bracketed citation preservation check
        src_cites = set(BRACKET_CITE_RE.findall(s_txt))
        trn_cites = set(BRACKET_CITE_RE.findall(t_txt))
        dropped_cites = sorted(c for c in src_cites if c not in trn_cites)
        if dropped_cites:
            errors.append(f"[{pid}] Dropped or altered citation marker(s): {dropped_cites}")

        # 3. Glossary consistency check
        s_low = s_txt.lower()
        for ge in gloss_entries:
            st = str(ge.get("source_term") or "").strip()
            tt = str(ge.get("target_term") or "").strip()
            acr = str(ge.get("acronym") or "").strip()
            if not st or not tt:
                continue
            term_in_src = (st.lower() in s_low) or (acr and re.search(rf"\b{re.escape(acr)}\b", s_txt))
            if term_in_src:
                if (tt not in t_txt) and (not acr or acr not in t_txt):
                    glossary_violations += 1
                    errors.append(f"[{pid}] Glossary drift: source contains '{st}' ({acr or 'no acr'}), expected '{tt}' in translation")

        # 4. Negation & hedge preservation check (EN -> ZH)
        if EN_NEG_RE.search(s_txt) and not (ZH_NEG_RE.search(t_txt) or EN_NEG_RE.search(t_txt)):
            negation_flags += 1
            warnings.append(f"[{pid}] Source contains negation cue but no negation marker detected in translation; verify polarity.")
        if EN_HEDGE_RE.search(s_txt) and OVERCLAIM_ZH_RE.search(t_txt):
            errors.append(f"[{pid}] Hedge distortion: hedged source claim translated with absolute overclaim wording.")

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
            if "change_records" not in res and "change_log" not in res:
                warnings.append("Recommended Harbor field 'change_records' missing in result.json")

    return {
        "passed": len(errors) == 0,
        "checked_segments": checked_pairs,
        "total_source_segments": len(src_by_id),
        "numeric_mismatch_segments": num_mismatches,
        "glossary_violations": glossary_violations,
        "negation_warnings": negation_flags,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Back-verify bilingual translation fidelity & Harbor contract.")
    parser.add_argument("--segments", required=True, help="segments.json from segment_and_glossary.py")
    parser.add_argument("--translation", required=True, help="bilingual_aligned.json")
    parser.add_argument("--glossary", default=None, help="glossary_locked.json")
    parser.add_argument("--result", default=None, help="/app/output/result.json")
    parser.add_argument("--case", default=None, help="/input/case.json")
    parser.add_argument("--out", default=None, help="Optional output report JSON path")
    args = parser.parse_args()

    rep = verify_all(
        Path(args.segments),
        Path(args.translation),
        Path(args.glossary) if args.glossary else None,
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
