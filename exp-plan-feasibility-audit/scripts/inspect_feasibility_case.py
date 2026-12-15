#!/usr/bin/env python3
"""
inspect_feasibility_case.py — Extracts versioned candidate plans, equipment/material
inventories, prospective resource/price/booking contracts, and finite parameter domains
for exp-plan-feasibility-audit (challenge-2e2c5820).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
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


def _normalize_params(raw: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            rec = dict(v) if isinstance(v, dict) else {"values": v if isinstance(v, list) else [v]}
            rec.setdefault("name", k)
            out[k] = rec
    elif isinstance(raw, list):
        for i, item in enumerate(raw, 1):
            if isinstance(item, dict):
                rec = dict(item)
                nm = str(rec.get("name") or rec.get("id") or f"param_{i}")
                rec["name"] = nm
                out[nm] = rec
    return out


def inspect_feasibility_case(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json" if (input_dir / "case.json").is_file() else input_dir / "input.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    source_docs: List[Dict[str, Any]] = []
    candidate_plans: List[Dict[str, Any]] = list(case_data.get("candidate_plans") or case_data.get("plans") or [])
    equipment_inventory: Dict[str, Any] = dict(case_data.get("equipment_inventory") or case_data.get("inventory") or {})

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in {"case.json", "input.json", "task.md"}:
            continue
        rel = str(p.relative_to(input_dir))
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                source_docs.append({"file": rel, "kind": "json"})
                if isinstance(obj, dict):
                    if isinstance(obj.get("candidate_plans"), list) and not candidate_plans:
                        candidate_plans = obj["candidate_plans"]
                    if isinstance(obj.get("equipment_inventory"), dict) and not equipment_inventory:
                        equipment_inventory = obj["equipment_inventory"]
            except Exception as exc:
                source_docs.append({"file": rel, "error": str(exc)})
        elif ext in {".md", ".txt", ".csv", ".tsv"}:
            source_docs.append({"file": rel, "kind": ext.lstrip("."), "excerpt": p.read_text(encoding="utf-8", errors="replace")[:8000]})
        elif ext == ".pdf":
            txt = _read_pdf_text(p)
            source_docs.append({"file": rel, "kind": "pdf", "char_count": len(txt), "excerpt": txt[:10000]})

    pricing = case_data.get("pricing") or case_data.get("resource_contract") or {}
    budgets = case_data.get("budgets") or case_data.get("limits") or {
        "max_budget": case_data.get("max_budget"),
        "max_hours": case_data.get("max_hours"),
    }

    ctx = {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or ""),
        "candidate_plans": candidate_plans,
        "equipment_inventory": equipment_inventory,
        "parameters": _normalize_params(case_data.get("parameters") or case_data.get("parameter_domains") or {}),
        "pricing": pricing,
        "budgets": budgets,
        "output_contract_keys": _extract_contract_keys(case_data),
        "source_docs": source_docs,
        "task_md_excerpt": task_md[:3500],
    }
    (out_dir / "feasibility_context.json").write_text(json.dumps(ctx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Feasibility Assessment Context (`{ctx['case_id']}`)",
        f"- Candidate plans discovered: `{len(candidate_plans)}`",
        f"- Equipment inventory items: `{len(equipment_inventory)}`",
        f"- Finite parameter domains: `{list(ctx['parameters'].keys())}`",
        f"- Budgets: `{budgets}` | Pricing: `{pricing}`",
        f"- Required `output_contract` keys: `{ctx['output_contract_keys']}`",
    ]
    (out_dir / "feasibility_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ctx


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect versioned plans & resource contracts for feasibility review.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/feas")
    args = parser.parse_args()
    ctx = inspect_feasibility_case(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps({"case_id": ctx["case_id"], "plans": len(ctx["candidate_plans"]), "params": len(ctx["parameters"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
