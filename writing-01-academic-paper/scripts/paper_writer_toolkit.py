#!/usr/bin/env python3
"""
paper_writer_toolkit.py — Multi-format research material indexer and 3-way
consistency / provenance / Harbor output_contract auditor for Writing 01.
100% Python 3.8+ stdlib.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d+(?:\.\d+)?(?![A-Za-z0-9_])")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Scheme|图|表)\s*[A-Za-z]?\d+(?:[.\-]\d+)?[A-Za-z]?", re.IGNORECASE)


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

    cit_keys: Set[str] = set()
    fig_labels: Set[str] = set()
    tables: List[Dict[str, Any]] = []
    blobs: List[str] = []
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            rows = [[c.strip() for c in r] for r in csv.reader(p.open("r", encoding="utf-8", errors="replace"), delimiter=delim) if any(c.strip() for c in r)]
            if rows:
                tables.append({"file": rel, "headers": rows[0], "rows": rows[1:]})
            blobs.append(p.read_text(encoding="utf-8", errors="replace"))
        elif suf == ".bib":
            txt = p.read_text(encoding="utf-8", errors="replace")
            blobs.append(txt)
            cit_keys.update(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", txt))
        elif suf in (".md", ".txt", ".tex", ".json"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            blobs.append(txt)
            fig_labels.update(FIG_TAB_RE.findall(txt))
            if suf == ".json":
                try:
                    jd = json.loads(txt)
                    items = jd if isinstance(jd, list) else (jd.get("references") or jd.get("papers") or [])
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict) and (it.get("key") or it.get("id")):
                                cit_keys.add(str(it.get("key") or it.get("id")))
                except Exception:
                    pass

    if case_data:
        blobs.append(json.dumps(case_data, ensure_ascii=False))
    src_nums = sorted(set(NUM_RE.findall("\n".join(blobs))))

    index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "source_files": source_files,
        "tables": tables,
        "source_numbers": src_nums,
        "fig_table_labels": sorted(fig_labels),
        "available_citation_keys": sorted(cit_keys),
    }
    (out_dir / "material_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Academic Paper Material Digest",
        f"- **Case ID**: `{index['case_id']}` | **Files ({len(source_files)})**: `{source_files}`",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        f"- **Citation keys**: `{index['available_citation_keys']}` | **Figure/Table labels**: `{index['fig_table_labels']}`",
        f"- **Grounded numbers ({len(src_nums)})**: {', '.join(src_nums[:40])}",
    ]
    for tb in tables[:5]:
        lines.append(f"\n### Table `{tb['file']}` ({len(tb['rows'])} rows)\nHeaders: {tb['headers']}")
    (out_dir / "material_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(source_files), "tables": len(tables), "citation_keys": len(cit_keys), "digest_path": str(out_dir / "material_digest.md")}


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
    ms = str(bnd.get("manuscript_text") or "").strip()
    if len(ms) < 50:
        errors.append("bundle missing substantive 'manuscript_text'")

    # 1. Zero hallucinated citations
    valid_cites: Set[str] = set(idx.get("available_citation_keys") or [])
    if valid_cites:
        cited = set(re.findall(r"@([A-Za-z0-9_:\-.]+)", ms))
        for m in re.findall(r"\\cite[a-z]*\{([^}]+)\}", ms):
            for k in m.split(","):
                if k.strip():
                    cited.add(k.strip())
        bad_cites = sorted(k for k in cited if k not in valid_cites)
        if bad_cites:
            errors.append(f"Hallucinated citation key(s) not in input library: {bad_cites}")

    # 2. Numeric grounding check (multi-digit/decimal numbers vs input source_numbers)
    src_nums: Set[str] = set(idx.get("source_numbers") or [])
    if src_nums:
        ms_nums = set(NUM_RE.findall(ms))
        ungrounded = sorted(n for n in ms_nums if ("." in n or len(n) >= 3) and n not in src_nums and not re.match(r"^(?:19|20)\d{2}$", n))
        if ungrounded:
            errors.append(f"Ungrounded decimal/quantitative number(s) not found in input materials: {ungrounded[:12]}")

    # 3. Provenance map check
    pmap = bnd.get("provenance_map") or []
    if not isinstance(pmap, list) or not pmap:
        errors.append("Missing non-empty 'provenance_map[]' tracing factual claims to input sources.")

    # 4. Section heading presence check
    headings = re.findall(r"(?m)^#{1,3}\s+(.+)$", ms)
    if not headings:
        warnings.append("Manuscript has no Markdown section headings (# / ##); ensure editable section hierarchy.")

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
        "heading_count": len(headings),
        "provenance_entries": len(pmap),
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
    parser = argparse.ArgumentParser(description="Academic paper material indexer & consistency auditor (Writing 01).")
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
