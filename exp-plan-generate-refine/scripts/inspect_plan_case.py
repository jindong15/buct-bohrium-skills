#!/usr/bin/env python3
"""
inspect_plan_case.py — Extracts scientific source materials, finite parameter domains,
and explicit organizer prospective resource/price/booking contracts for
exp-plan-generate-refine (challenge-cf1995b5).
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
        p = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, check=False)
        if p.returncode == 0:
            return p.stdout
    return ""


def _read_xlsx_stdlib(path: Path) -> Dict[str, List[List[str]]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out: Dict[str, List[List[str]]] = {}
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in sr.findall(f"{ns}si")]
        snames: List[str] = []
        if "xl/workbook.xml" in names:
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            snames = [s.attrib.get("name", "") for s in wb.findall(f".//{ns}sheet")]
        sfiles = sorted((n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)), key=lambda s: int(re.findall(r"\d+", s)[-1]))
        for idx, sf in enumerate(sfiles):
            nm = snames[idx] if idx < len(snames) and snames[idx] else f"Sheet{idx + 1}"
            root = ET.fromstring(zf.read(sf))
            rows = []
            for r in root.findall(f".//{ns}row"):
                vals = []
                for c in r.findall(f"{ns}c"):
                    t = c.attrib.get("t", "")
                    if t == "inlineStr":
                        el = c.find(f"{ns}is")
                        vals.append("".join(el.itertext()) if el is not None else "")
                    else:
                        v = c.find(f"{ns}v")
                        raw = v.text if (v is not None and v.text is not None) else ""
                        vals.append(shared[int(raw)] if (t == "s" and raw.isdigit() and int(raw) < len(shared)) else raw)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            out[nm] = rows
    return out


def _normalize_params(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            rec = dict(v) if isinstance(v, dict) else {"values": v if isinstance(v, list) else [v]}
            rec.setdefault("name", k)
            out.append(rec)
    elif isinstance(raw, list):
        for i, item in enumerate(raw, 1):
            if isinstance(item, dict):
                rec = dict(item)
                rec.setdefault("name", rec.get("id") or f"param_{i}")
                out.append(rec)
    return out


def inspect_plan_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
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
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                extra_contracts.append({"file": rel, "data": obj})
                source_docs.append({"file": rel, "excerpt": json.dumps(obj, ensure_ascii=False)[:8000]})
            except Exception as exc:
                source_docs.append({"file": rel, "error": str(exc)})
        elif ext == ".xlsx":
            try:
                source_docs.append({"file": rel, "sheets": {k: v[:50] for k, v in _read_xlsx_stdlib(p).items()}})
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

    ctx = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "objective": case_data.get("objective") or case_data.get("goal") or "Source-grounded experimental plan generation",
        "required_versions": int(case_data.get("required_candidate_versions") or case_data.get("candidate_plan_count") or 3),
        "parameters": _normalize_params(case_data.get("parameters") or case_data.get("parameter_domains") or []),
        "pricing": pricing,
        "budgets": budgets,
        "equipment": case_data.get("equipment") or case_data.get("resources") or [],
        "extra_contracts": extra_contracts,
        "output_contract_keys": _extract_contract_keys(case_data),
        "source_docs": source_docs,
        "task_md_excerpt": task_md[:3500],
    }
    (out_dir / "plan_context.json").write_text(json.dumps(ctx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Experimental Plan Generation Context (`{ctx['case_id']}`)",
        f"- Objective: {ctx['objective']}",
        f"- Required versioned candidate plans: `{ctx['required_versions']}`",
        f"- Parameters ({len(ctx['parameters'])}): {[p['name'] for p in ctx['parameters']]}",
        f"- Budgets: `{ctx['budgets']}` | Pricing: `{ctx['pricing']}`",
        f"- Required `output_contract` keys: `{ctx['output_contract_keys']}`",
        f"- Source docs loaded: {[d['file'] for d in source_docs]}",
    ]
    (out_dir / "plan_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ctx


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect scientific sources, finite domains & resource contracts.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/plan")
    args = parser.parse_args()
    ctx = inspect_plan_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({"case_id": ctx["case_id"], "params": len(ctx["parameters"]), "docs": len(ctx["source_docs"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
