#!/usr/bin/env python3
"""
methods_fact_auditor.py — Experimental artifact fact extractor (configs, code,
logs, CSV, notes) and deterministic parameter-table / body-prose / source-ledger
consistency auditor for Writing 09 (Methods & Experiments Section Writing).
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


PARAM_LINE_RE = re.compile(
    r"^\s*['\"]?([A-Za-z][A-Za-z0-9_.\-]{1,40})['\"]?\s*[:=]\s*['\"]?([^\s,#;\"'\]\)\}][^,#;\"'\]\)\}]{0,60})['\"]?"
)
REPRO_SLOTS = {
    "random_seed": re.compile(r"\b(?:seed|random_state|manual_seed)\b", re.IGNORECASE),
    "hardware": re.compile(r"\b(?:gpu|cuda|a100|v100|rtx|cpu|tpu|ram|gb\s+memory|nvidia)\b", re.IGNORECASE),
    "software_version": re.compile(r"\b(?:python|pytorch|torch|tensorflow|scikit-learn|numpy|scipy|cuda)\s*[=v:]?\s*\d+\.\d+", re.IGNORECASE),
    "dataset_split": re.compile(r"\b(?:train|val(?:idation)?|test|split|fold|cross-validation)\b", re.IGNORECASE),
    "repeats_or_runs": re.compile(r"\b(?:repeat|runs?|trials?|seeds?|replicates?|epochs?)\b", re.IGNORECASE),
}


def _flatten_json(obj: Any, prefix: str = "") -> List[tuple]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            nxt = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, (dict, list)):
                out.extend(_flatten_json(v, nxt))
            elif v is not None:
                out.append((nxt, str(v)))
    elif isinstance(obj, list) and len(obj) <= 10 and all(not isinstance(x, (dict, list)) for x in obj):
        out.append((prefix, ", ".join(str(x) for x in obj)))
    return out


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
    return keys


def run_extract(input_dir: Path, out_path: Path) -> Dict[str, Any]:
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}

    facts: List[Dict[str, Any]] = []
    by_key: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_text_parts: List[str] = []
    source_files: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        if p.suffix.lower() not in (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".sh", ".log", ".txt", ".md", ".csv", ".tsv"):
            continue
        rel = str(p.relative_to(input_dir))
        source_files.append(rel)
        raw = p.read_text(encoding="utf-8", errors="replace")
        all_text_parts.append(raw)

        if p.suffix.lower() == ".json":
            try:
                data = json.loads(raw)
                for k, v in _flatten_json(data):
                    rec = {"key": k.split(".")[-1].lower(), "full_key": k, "value": v.strip(), "source_file": rel, "line": None}
                    facts.append(rec)
                    by_key[rec["key"]].append(rec)
                continue
            except Exception:
                pass

        for lno, line in enumerate(raw.splitlines(), start=1):
            m = PARAM_LINE_RE.match(line)
            if m:
                k = m.group(1).strip().lower()
                v = m.group(2).strip()
                if len(v) <= 60 and k not in ("import", "from", "return", "def", "class", "if", "for"):
                    rec = {"key": k, "full_key": m.group(1).strip(), "value": v, "source_file": rel, "line": lno}
                    facts.append(rec)
                    by_key[k].append(rec)

    # Detect cross-file conflicts (same parameter key assigned distinct values across files!)
    conflicts: List[Dict[str, Any]] = []
    for k, recs in sorted(by_key.items()):
        vals = sorted({r["value"] for r in recs})
        if len(vals) > 1:
            conflicts.append({
                "parameter": k,
                "observed_values": vals,
                "occurrences": [{"file": r["source_file"], "line": r["line"], "value": r["value"]} for r in recs],
                "action_required": "Do NOT silently pick one; record conflict and flag for author confirmation.",
            })

    combined_blob = "\n".join(all_text_parts)
    missing_repro = [slot for slot, rx in REPRO_SLOTS.items() if not rx.search(combined_blob)]

    ledger = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "source_files": source_files,
        "fact_count": len(facts),
        "config_conflicts": conflicts,
        "missing_repro_slots": missing_repro,
        "extracted_facts": facts[:400],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"source_files": len(source_files), "fact_count": len(facts), "config_conflicts": len(conflicts), "missing_repro_slots": missing_repro}


def run_verify(ledger_path: Path, bundle_path: Path, result_path: Optional[Path], case_path: Optional[Path], out_path: Optional[Path]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))

    valid_files = set(ledger.get("source_files") or [])
    key_to_vals: Dict[str, Set[str]] = defaultdict(set)
    for f in (ledger.get("extracted_facts") or []):
        key_to_vals[str(f["key"]).lower()].add(str(f["value"]).strip().lower())
        key_to_vals[str(f["full_key"]).lower()].add(str(f["value"]).strip().lower())

    text = str(bnd.get("manuscript_text") or "").strip()
    if len(text) < 120:
        errors.append("manuscript_text is missing or too short (<120 chars)")

    # 1. Parameter table vs fact ledger & body consistency
    ptable = bnd.get("parameter_table") or []
    if not isinstance(ptable, list) or not ptable:
        errors.append("Missing non-empty 'parameter_table'")
    else:
        for i, row in enumerate(ptable):
            pname = str(row.get("name") or "").strip()
            pval = str(row.get("value") or "").strip()
            psrc = str(row.get("source_file") or row.get("source") or "").strip()
            if not pname or not pval:
                errors.append(f"parameter_table[{i}] missing 'name' or 'value'")
                continue
            if not psrc:
                errors.append(f"parameter_table[{i}]({pname}): missing provenance 'source_file'")
            elif psrc.lower() not in ("unreported", "author_confirmation_required") and valid_files and not any(psrc.endswith(vf) or vf.endswith(psrc) for vf in valid_files):
                warnings.append(f"parameter_table[{i}]({pname}): source_file '{psrc}' not found directly in ledger source_files")

            # Verify parameter value matches ledger when key exists in ledger!
            known = key_to_vals.get(pname.lower())
            if known and pval.lower() not in ("unreported", "conflict"):
                if not any(kv in pval.lower() or pval.lower() in kv for kv in known):
                    errors.append(f"parameter_table[{i}]({pname}): value '{pval}' contradicts source ledger values {sorted(known)}")

            # Check body alignment for concrete numeric parameter values
            if pval.lower() not in ("unreported", "conflict") and re.search(r"\d", pval):
                core_num = re.search(r"\d+(?:\.\d+)?(?:e[-+]?\d+)?", pval, re.IGNORECASE)
                if core_num and core_num.group(0).lower() not in text.lower():
                    warnings.append(f"parameter_table[{i}]({pname}={pval}): numeric value not echoed in manuscript_text; check table-to-text alignment.")

    # 2. Verify all detected config conflicts & missing repro slots are transparently disclosed!
    gaps = bnd.get("gaps_and_author_confirmation") or []
    gap_blob = json.dumps(gaps, ensure_ascii=False).lower() + " " + text.lower()
    for c in (ledger.get("config_conflicts") or []):
        if c["parameter"].lower() not in gap_blob:
            errors.append(f"Detected config conflict on '{c['parameter']}' ({c['observed_values']}) was NOT disclosed in gaps_and_author_confirmation or manuscript_text.")
    if ledger.get("missing_repro_slots") and not gaps:
        errors.append(f"Missing reproducibility slots {ledger['missing_repro_slots']} detected in input, but gaps_and_author_confirmation is empty.")

    # 3. Limitations check (must not be empty)
    if not bnd.get("limitations"):
        warnings.append("Missing concrete failure-mode 'limitations' list.")

    # 4. Harbor contract check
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
                errors.append(f"result.json missing output_contract keys: {missing_c}")
            for req in ("status", "sources", "uncertainty"):
                if req not in res:
                    errors.append(f"result.json missing required Harbor field '{req}'")

    rep = {
        "passed": len(errors) == 0,
        "parameter_rows_checked": len(ptable) if isinstance(ptable, list) else 0,
        "config_conflicts_in_input": len(ledger.get("config_conflicts") or []),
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
    parser = argparse.ArgumentParser(description="Extract experimental facts & audit Methods/Experiments consistency.")
    parser.add_argument("--mode", required=True, choices=["extract", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "extract":
        print(json.dumps(run_extract(Path(args.input_dir), Path(args.out)), ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.ledger), Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
