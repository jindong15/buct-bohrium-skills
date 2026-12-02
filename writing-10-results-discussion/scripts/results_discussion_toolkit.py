#!/usr/bin/env python3
"""
results_discussion_toolkit.py — Quantitative data/table/stat indexer and
Results-vs-Discussion fidelity & Harbor output_contract auditor for Writing 10.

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
RESULTS_SPECULATION_RE = re.compile(
    r"\b(?:we\s+(?:speculate|hypothesize|propose\s+that\s+the\s+underlying\s+mechanism)|proves?\s+causally|broad\s+literature\s+consensus|future\s+clinical\s+work\s+should)\b",
    re.IGNORECASE,
)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"\b(?:proves?\s+that|conclusively\s+demonstrates?|causes?\s+irreversibly|undoubtedly\s+guarantees?)\b",
    re.IGNORECASE,
)
WEAK_STAT_RE = re.compile(r"(?:not\s+significant|non[- ]significant|ns\b|p\s*(?:>=|>|=)\s*0\.[1-9]|p\s*=\s*0\.0[5-9])", re.IGNORECASE)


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

    tables: List[Dict[str, Any]] = []
    source_texts: List[str] = []
    cit_keys: Set[str] = set()
    fig_tab_labels: Set[str] = set()
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            rows = list(csv.reader(p.open("r", encoding="utf-8", errors="replace"), delimiter=delim))
            rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
            if rows:
                tables.append({"file": rel, "headers": rows[0], "rows": rows[1:]})
            source_texts.append(p.read_text(encoding="utf-8", errors="replace"))
        elif suf == ".bib":
            txt = p.read_text(encoding="utf-8", errors="replace")
            source_texts.append(txt)
            cit_keys.update(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", txt))
        elif suf in (".md", ".txt", ".tex", ".json"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            source_texts.append(txt)
            fig_tab_labels.update(FIG_TAB_RE.findall(txt))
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
        case_txt = json.dumps(case_data, ensure_ascii=False)
        source_texts.append(case_txt)
        fig_tab_labels.update(FIG_TAB_RE.findall(case_txt))

    all_blob = "\n".join(source_texts)
    source_nums = sorted(set(NUM_RE.findall(all_blob)))

    ledger = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "source_files": source_files,
        "tables": tables,
        "source_numbers": source_nums,
        "fig_table_labels": sorted(fig_tab_labels),
        "available_citation_keys": sorted(cit_keys),
    }
    (out_dir / "data_ledger.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Results & Discussion Data Compact Digest",
        f"- **Case ID**: `{ledger['case_id']}` | **Files**: `{source_files}`",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        f"- **Figure/Table anchors**: `{ledger['fig_table_labels']}`",
        f"- **Citation keys**: `{ledger['available_citation_keys']}`",
        f"- **Observed source numbers ({len(source_nums)})**: {', '.join(source_nums[:40])}",
    ]
    if tables:
        lines.append(f"\n## Extracted Tables ({len(tables)})")
        for tb in tables:
            lines.append(f"### `{tb['file']}` ({len(tb['rows'])} rows)")
            lines.append("| " + " | ".join(tb["headers"]) + " |")
            lines.append("| " + " | ".join(["---"] * len(tb["headers"])) + " |")
            for r in tb["rows"][:12]:
                lines.append("| " + " | ".join(r) + " |")
    (out_dir / "results_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {"tables": len(tables), "source_numbers": len(source_nums), "digest_path": str(out_dir / "results_digest.md")}


def run_verify(
    ledger_path: Path,
    bundle_path: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    led = json.loads(ledger_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))

    res_txt = str(bnd.get("results_text") or "").strip()
    disc_txt = str(bnd.get("discussion_text") or "").strip()
    if not res_txt:
        errors.append("bundle missing non-empty 'results_text'")
    if not disc_txt:
        errors.append("bundle missing non-empty 'discussion_text'")

    # 1. Strict Results vs Discussion functional separation
    if RESULTS_SPECULATION_RE.search(res_txt):
        errors.append("Results section contains mechanistic speculation or literature/future-work leakage; move interpretation to Discussion.")

    # 2. Causality boundary check
    if CAUSAL_OVERCLAIM_RE.search(res_txt + "\n" + disc_txt):
        errors.append("Causal/definitive overclaim detected ('proves that' / 'conclusively demonstrates'); calibrate to observed statistical strength.")

    # 3. Numeric grounding of data_to_text_map
    src_nums: Set[str] = set(led.get("source_numbers") or [])
    dmap = bnd.get("data_to_text_map") or []
    if not isinstance(dmap, list) or not dmap:
        errors.append("Missing 'data_to_text_map[]' linking reported metrics back to figures/tables.")
    else:
        for i, item in enumerate(dmap, start=1):
            val = str(item.get("metric_value") or "")
            anc = str(item.get("source_anchor") or "").strip()
            if not anc:
                errors.append(f"[data_map#{i}] Missing 'source_anchor'")
            for num in NUM_RE.findall(val):
                if src_nums and num not in src_nums:
                    warnings.append(f"[data_map#{i}] Numeric value '{num}' not verbatim in source_numbers; verify unit/rounding conversion.")

    # Check if major numbers introduced in Results are completely absent from source ledger
    res_nums = set(NUM_RE.findall(res_txt))
    # Ignore small structural indices 1-9 (like Fig. 1, Table 2) when checking possible fabricated decimals/stats
    ungrounded_stats = sorted(n for n in res_nums if ("." in n or len(n) >= 2) and src_nums and n not in src_nums)
    if ungrounded_stats:
        errors.append(f"Results section cites ungrounded multi-digit/decimal metric(s) not present in input data: {ungrounded_stats[:12]}")

    # 4. Limitations presence in Discussion
    lims = bnd.get("limitations") or []
    if not lims and "limitation" not in disc_txt.lower() and "局限" not in disc_txt:
        warnings.append("Discussion should explicitly articulate concrete method/sample/measurement limitations.")

    # 5. Zero hallucinated Pandoc/LaTeX citation keys
    valid_cites: Set[str] = set(led.get("available_citation_keys") or [])
    if valid_cites:
        cited = set(re.findall(r"@([A-Za-z0-9_:\-.]+)", res_txt + "\n" + disc_txt))
        for m in re.findall(r"\\cite[a-z]*\{([^}]+)\}", res_txt + "\n" + disc_txt):
            for k in m.split(","):
                if k.strip():
                    cited.add(k.strip())
        bad_cites = sorted(k for k in cited if k not in valid_cites)
        if bad_cites:
            errors.append(f"Hallucinated citation key(s) not in input bibliography: {bad_cites}")

    # 6. Harbor output_contract verification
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
        "data_map_entries": len(dmap),
        "ungrounded_metrics": ungrounded_stats,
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
    parser = argparse.ArgumentParser(description="Results & Discussion data indexer and separation auditor (Writing 10).")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out_dir))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.ledger),
        Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
