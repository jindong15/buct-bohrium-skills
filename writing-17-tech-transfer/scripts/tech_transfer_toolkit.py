#!/usr/bin/env python3
"""
tech_transfer_toolkit.py — Source fact/qualifier/acronym indexer and audience
adaptation, anti-sensationalism, and Harbor output_contract auditor for Writing 17.
100% Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d+(?:\.\d+)?(?![A-Za-z0-9_])")
ACR_RE = re.compile(r"\b([A-Z]{2,8})\b")
QUALIFIER_RE = re.compile(
    r"\b(?:in\s+vitro|in\s+vivo|mouse\s+model|mice|animal\s+model|pilot|preliminary|correlat(?:es?|ed)|associated\s+with|small\s+sample|phase\s+[12I])\b|(?:体外|小鼠模型|动物实验|初步|试点|相关|小样本)",
    re.IGNORECASE,
)
SENSATIONAL_RE = re.compile(
    r"(?:彻底治愈|完全替代|百分百有效|颠覆性奇迹|立竿见影治愈)|\b(?:miracle\s+cure|completely\s+cures?|100%\s+effective|proves?\s+conclusively|eliminates?\s+all\s+risk)\b",
    re.IGNORECASE,
)
COMMON_ABBR = {"DNA", "RNA", "AI", "CO", "UV", "IR", "PH", "US", "UK", "EU", "UN", "IT", "TV", "ID", "VS", "OK", "SD", "CI"}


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


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    blobs: List[str] = []
    source_files: List[str] = []
    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".md", ".txt", ".json", ".tex"):
            blobs.append(p.read_text(encoding="utf-8", errors="replace"))
            source_files.append(str(p.relative_to(input_dir)))

    all_txt = "\n".join(blobs)
    src_nums = sorted(set(NUM_RE.findall(all_txt)))
    acronyms = sorted(a for a in set(ACR_RE.findall(all_txt)) if a not in COMMON_ABBR)
    qualifiers = sorted(set(m.group(0).lower() for m in QUALIFIER_RE.finditer(all_txt)))

    index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "source_files": source_files,
        "source_numbers": src_nums,
        "source_acronyms": acronyms[:40],
        "critical_qualifiers": qualifiers,
    }
    (out_dir / "source_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Research Tech-Transfer Inspection Digest",
        f"- **Case ID**: `{index['case_id']}` | **Files**: `{source_files}`",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        f"- **Technical Acronyms to expand or simplify**: `{acronyms[:25]}`",
        f"- **Critical Scope Qualifiers (MUST preserve!)**: `{qualifiers}`",
        f"- **Key Source Numbers**: {', '.join(src_nums[:35])}",
    ]
    (out_dir / "transfer_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(source_files), "acronyms": len(acronyms), "qualifiers": len(qualifiers), "digest_path": str(out_dir / "transfer_digest.md")}


def run_verify(
    index_path: Path,
    bundle_path: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx = json.loads(index_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))
    txt = str(bnd.get("adapted_text") or "").strip()
    if len(txt) < 50:
        errors.append("bundle missing substantive 'adapted_text'")

    # 1. Anti-sensationalism / overclaim check
    sens = sorted(set(m.group(0) for m in SENSATIONAL_RE.finditer(txt)))
    if sens:
        errors.append(f"Sensational or ungrounded causal overclaim detected: {sens}")

    # 2. Scope qualifier retention (if source has animal/in-vitro/pilot qualifiers, adapted text must keep a scope qualifier)
    if idx.get("critical_qualifiers") and not QUALIFIER_RE.search(txt):
        errors.append(
            f"Critical scope qualifier(s) from source ({idx['critical_qualifiers'][:5]}) were dropped during simplification; preserve study boundary!"
        )

    # 3. Unexplained acronym check for non-specialist audience
    used_acrs = [a for a in set(ACR_RE.findall(txt)) if a not in COMMON_ABBR]
    for a in sorted(used_acrs):
        # Accept if defined via '(ACR)' or '（ACR）' anywhere in adapted_text
        if not re.search(rf"[（(]\s*{re.escape(a)}\s*[)）]", txt):
            warnings.append(f"Acronym '{a}' appears in adapted_text without parenthetical expansion; expand on first use for readability.")

    # 4. Must-keep facts & adaptation log presence
    alog = bnd.get("adaptation_log") or []
    if not isinstance(alog, list) or not alog:
        errors.append("Missing non-empty 'adaptation_log[]' recording keep/compress/drop decisions and rationales.")

    # 5. Harbor output_contract verification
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

    rep = {
        "passed": len(errors) == 0,
        "adaptation_log_entries": len(alog),
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Tech-transfer & scientific communication auditor (Writing 17).")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--index", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        print(json.dumps(run_inspect(Path(args.input_dir), Path(args.out_dir)), ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.index), Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
