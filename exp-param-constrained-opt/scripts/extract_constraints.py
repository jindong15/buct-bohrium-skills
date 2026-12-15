#!/usr/bin/env python3
"""
extract_constraints.py — Stdlib-only (+ optional pymupdf/pypdf/pdftotext)
constraint, finite-domain, and resource/price/booking extractor for
exp-param-constrained-opt (challenge-ec02b694, v2).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "mandatory_fields", "required"):
            if isinstance(oc.get(k), list):
                for x in oc[k]:
                    keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for x in oc:
            keys.add(x["name"] if isinstance(x, dict) and "name" in x else str(x))
    return sorted(keys)


def _read_pdf_text(path: Path) -> str:
    if importlib.util.find_spec("fitz") is not None:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(path))
            return "\n".join(pg.get_text("text") for pg in doc)
        except Exception:
            pass
    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(path))
                return "\n".join((pg.extract_text() or "") for pg in reader.pages)
            except Exception:
                pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=60)
        if proc.returncode == 0:
            return proc.stdout
    return ""


def _read_xlsx_tables_stdlib(path: Path) -> Dict[str, List[List[str]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out: Dict[str, List[List[str]]] = {}
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sr.findall(f"{ns}si"):
                shared.append("".join(si.itertext()))
        sheet_names = [f"Sheet{i}" for i in range(1, 50)]
        if "xl/workbook.xml" in names:
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            parsed = [s.attrib.get("name", "") for s in wb.findall(f".//{ns}sheet")]
            if parsed:
                sheet_names = parsed
        sheet_files = sorted(
            (n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)),
            key=lambda s: int(re.findall(r"\d+", s)[-1]),
        )
        for idx, sf in enumerate(sheet_files):
            sname = sheet_names[idx] if idx < len(sheet_names) else sf
            root = ET.fromstring(zf.read(sf))
            rows: List[List[str]] = []
            for r in root.findall(f".//{ns}row"):
                vals: List[str] = []
                for c in r.findall(f"{ns}c"):
                    t = c.attrib.get("t", "")
                    if t == "inlineStr":
                        is_el = c.find(f"{ns}is")
                        vals.append("".join(is_el.itertext()) if is_el is not None else "")
                    else:
                        v = c.find(f"{ns}v")
                        raw = v.text if (v is not None and v.text is not None) else ""
                        if t == "s" and raw.isdigit() and int(raw) < len(shared):
                            vals.append(shared[int(raw)])
                        else:
                            vals.append(raw)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            out[sname] = rows
    return out


def _normalize_parameters(raw: Any) -> List[Dict[str, Any]]:
    params: List[Dict[str, Any]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            rec = dict(v) if isinstance(v, dict) else {"value": v}
            rec.setdefault("name", k)
            params.append(rec)
    elif isinstance(raw, list):
        for idx, item in enumerate(raw, 1):
            if isinstance(item, dict):
                rec = dict(item)
                rec.setdefault("name", rec.get("id") or f"param_{idx}")
                params.append(rec)
    return params


def extract_constraints(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    source_docs: List[Dict[str, Any]] = []
    extra_contracts: List[Dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext in {".md", ".txt", ".csv", ".tsv"}:
            source_docs.append({"file": rel, "excerpt": p.read_text(encoding="utf-8", errors="replace")[:10000]})
        elif ext == ".json":
            try:
                jobj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                extra_contracts.append({"file": rel, "data": jobj})
                source_docs.append({"file": rel, "excerpt": json.dumps(jobj, ensure_ascii=False)[:8000]})
            except Exception as exc:
                source_docs.append({"file": rel, "error": str(exc)})
        elif ext == ".xlsx":
            try:
                tables = _read_xlsx_tables_stdlib(p)
                source_docs.append({"file": rel, "sheets": {k: v[:60] for k, v in tables.items()}})
            except Exception as exc:
                source_docs.append({"file": rel, "error": str(exc)})
        elif ext == ".pdf":
            txt = _read_pdf_text(p)
            source_docs.append({"file": rel, "char_count": len(txt), "excerpt": txt[:12000]})

    pricing = case_data.get("pricing") or case_data.get("resource_contract") or case_data.get("costs") or {}
    budgets = case_data.get("budgets") or case_data.get("limits") or {
        "max_budget": case_data.get("max_budget") or case_data.get("budget_limit"),
        "max_hours": case_data.get("max_hours") or case_data.get("time_limit_hours"),
    }

    model = {
        "case_id": case_data.get("case_id") or "",
        "required_candidate_versions": int(case_data.get("required_candidate_versions") or case_data.get("candidate_plan_count") or 3),
        "parameters": _normalize_parameters(case_data.get("parameters") or case_data.get("parameter_domains") or []),
        "coupled_constraints": case_data.get("coupled_constraints") or case_data.get("constraints") or [],
        "pricing": pricing,
        "budgets": budgets,
        "extra_contracts": extra_contracts,
        "output_contract": case_data.get("output_contract") or {},
        "contract_keys": _extract_contract_keys(case_data),
        "source_docs": source_docs,
        "task_md_excerpt": task_md[:3500],
    }

    (out_dir / "constraint_model.json").write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    digest = [
        f"# Constrained Optimization Digest (`{model['case_id']}`)",
        f"- Required Candidate Versions: `{model['required_candidate_versions']}`",
        f"- Parameters ({len(model['parameters'])}): {[p['name'] for p in model['parameters']]}",
        f"- Budgets: `{model['budgets']}` | Pricing: `{model['pricing']}`",
        f"- Extra JSON contracts: {[c['file'] for c in extra_contracts]}",
        f"- Contract Keys: `{model['contract_keys']}`",
        f"- Source Docs Loaded: {[d['file'] for d in source_docs]}",
    ]
    (out_dir / "constraint_digest.md").write_text("\n".join(digest) + "\n", encoding="utf-8")
    return model


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract finite parameter domains, budgets & pricing contracts.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/opt")
    args = parser.parse_args()
    m = extract_constraints(Path(args.input_dir), Path(args.out_dir))
    print(f"Extracted constraint_model case_id={m['case_id']!r} params={len(m['parameters'])} docs={len(m['source_docs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
