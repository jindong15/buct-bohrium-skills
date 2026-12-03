#!/usr/bin/env python3
"""
kg_pipeline.py (v2) — Unified two-phase orchestrator for Reading 15
(Literature Knowledge Graph Builder).

Replaces a 6-command manual sequence with two single-command calls to stay well inside
Harbor's 64-request / 16,384-token budget:
  - `--phase prep`: runs `ingest_corpus.py` and emits compact `kg_digest.md` (<= 3 KB)
    with isolated paper metadata, JATS formula checks, paragraph index anchors, and
    declared `output_contract` fields from `case.json`.
  - `--phase finish`: runs `kg_verify_grounding.py` -> `kg_align_and_merge.py` ->
    `kg_verify_grounding.py` (aligned) -> `kg_query_engine.py` -> mirrors outputs ->
    `kg_export_and_validate.py` in a single atomic call.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


SCRIPTS_DIR = Path(__file__).resolve().parent


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return sorted(keys)


def _run_step(args: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def run_prep(input_dir: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = _run_step([sys.executable, str(SCRIPTS_DIR / "ingest_corpus.py"), "--input-dir", str(input_dir), "--out-dir", str(out_dir)])
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        return proc.returncode

    cidx_path = out_dir / "corpus_index.json"
    cidx = json.loads(cidx_path.read_text(encoding="utf-8"))
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.is_file() else {}
    ckeys = _extract_contract_keys(case_data)
    bounds = cidx.get("input_boundaries") or {}
    docs = cidx.get("documents") or []
    paras = cidx.get("paragraphs") or []

    lines = [
        f"# Literature KG Prep Digest (`case_id={cidx.get('case_id')}`)",
        f"- **Location scheme**: `{bounds.get('location_scheme')}` (`has_pdf_pages={bounds.get('has_pdf_pages')}`, `has_image_pixels={bounds.get('has_image_pixels')}`)",
        f"- **Distinct papers**: {bounds.get('distinct_paper_count')} (`has_independent_multi_paper={bounds.get('has_independent_multi_paper')}`)",
        f"- **Indexed paragraphs**: {len(paras)} | **Required `output_contract` fields**: `{ckeys}`",
        f"- **Artifacts**: `{out_dir / 'corpus_index.json'}`, `{out_dir / 'corpus_digest.md'}`",
        "\n## Isolated Paper Metadata (Never Cross-Copy!)",
    ]
    for d in docs[:6]:
        lines.append(f"- `{d.get('source_id')}` ({d.get('role')}): DOI=`{d.get('doi')}` | Title={str(d.get('title') or '')[:90]}")

    lines.append("\n## Paragraph Anchors Preview")
    for p in paras[:16]:
        lines.append(f"- `({p['source_id']}, {p['paragraph_id']})` [{p.get('section', '')}]: {p['verbatim_text'][:100]}")
    if len(paras) > 16:
        lines.append(f"- ... ({len(paras) - 16} more paragraphs in `corpus_digest.md`)")

    xml_audits = cidx.get("xml_formula_audits") or []
    fcount = sum(x.get("formula_paragraph_count", 0) for x in xml_audits)
    if fcount:
        lines.append(f"\n## JATS XML Formulas Detected ({fcount} paragraph(s)) — Check Before Extracting Entities")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `corpus_digest.md`)\n"
    (out_dir / "kg_digest.md").write_text(digest, encoding="utf-8")

    print(json.dumps({
        "phase": "prep",
        "case_id": cidx.get("case_id"),
        "distinct_paper_count": bounds.get("distinct_paper_count"),
        "total_paragraphs": len(paras),
        "digest_path": str(out_dir / "kg_digest.md"),
    }, ensure_ascii=False, indent=2))
    return 0


def run_finish(
    kg_path: Path,
    corpus_index: Path,
    work_dir: Path,
    export_dir: Path,
    case_path: Optional[Path],
    result_path: Optional[Path],
    base_graph: Optional[Path],
    queries_file: Optional[Path],
) -> int:
    work_dir.mkdir(parents=True, exist_ok=True)
    export_dir.mkdir(parents=True, exist_ok=True)

    # 1. Verify raw candidate KG grounding
    p1 = _run_step([
        sys.executable, str(SCRIPTS_DIR / "kg_verify_grounding.py"),
        "--kg", str(kg_path), "--corpus-index", str(corpus_index),
        "--out", str(work_dir / "grounding_check_raw.json"),
    ])
    if p1.returncode != 0:
        print(json.dumps({"phase": "finish", "failed_stage": "raw_grounding", "details": p1.stdout, "stderr": p1.stderr}, ensure_ascii=False, indent=2))
        return 1

    # 2. Conservative alignment & merge
    align_args = [
        sys.executable, str(SCRIPTS_DIR / "kg_align_and_merge.py"),
        "--incoming", str(kg_path), "--out", str(work_dir / "knowledge_graph.json"),
    ]
    if base_graph and base_graph.is_file():
        align_args.extend(["--base-graph", str(base_graph)])
    p2 = _run_step(align_args)
    if p2.returncode != 0:
        print(json.dumps({"phase": "finish", "failed_stage": "align_and_merge", "details": p2.stdout, "stderr": p2.stderr}, ensure_ascii=False, indent=2))
        return 1

    # 3. Verify aligned KG grounding
    p3 = _run_step([
        sys.executable, str(SCRIPTS_DIR / "kg_verify_grounding.py"),
        "--kg", str(work_dir / "knowledge_graph.json"), "--corpus-index", str(corpus_index),
        "--out", str(work_dir / "grounding_check_aligned.json"),
    ])
    if p3.returncode != 0:
        print(json.dumps({"phase": "finish", "failed_stage": "aligned_grounding", "details": p3.stdout, "stderr": p3.stderr}, ensure_ascii=False, indent=2))
        return 1

    # 4. Execute >= 4 real queries
    q_args = [
        sys.executable, str(SCRIPTS_DIR / "kg_query_engine.py"),
        "--kg", str(work_dir / "knowledge_graph.json"), "--out", str(work_dir / "query_results.json"),
    ]
    if queries_file and queries_file.is_file():
        q_args.extend(["--queries", str(queries_file)])
    p4 = _run_step(q_args)
    if p4.returncode != 0:
        print(json.dumps({"phase": "finish", "failed_stage": "query_engine", "details": p4.stdout, "stderr": p4.stderr}, ensure_ascii=False, indent=2))
        return 1

    shutil.copy2(work_dir / "knowledge_graph.json", export_dir / "knowledge_graph.json")
    shutil.copy2(work_dir / "query_results.json", export_dir / "query_results.json")

    # 5. Export GraphML, Mermaid, Markdown + validate final result.json contract
    exp_args = [
        sys.executable, str(SCRIPTS_DIR / "kg_export_and_validate.py"),
        "--kg", str(export_dir / "knowledge_graph.json"),
        "--corpus-index", str(corpus_index),
        "--queries", str(export_dir / "query_results.json"),
        "--export-dir", str(export_dir),
        "--report-out", str(work_dir / "validation_report.json"),
    ]
    if result_path:
        exp_args.extend(["--result", str(result_path)])
    if case_path and case_path.is_file():
        exp_args.extend(["--case", str(case_path)])

    p5 = _run_step(exp_args)
    if p5.returncode != 0:
        print(json.dumps({"phase": "finish", "failed_stage": "export_and_validate", "details": p5.stdout, "stderr": p5.stderr}, ensure_ascii=False, indent=2))
        return 1

    val = json.loads((work_dir / "validation_report.json").read_text(encoding="utf-8"))
    print(json.dumps({"phase": "finish", "passed": val.get("passed", False), "validation": val}, ensure_ascii=False, indent=2))
    return 0 if val.get("passed") else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified 2-phase KG pipeline (Reading 15 v2).")
    parser.add_argument("--phase", required=True, choices=["prep", "finish"])
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out-dir", default="/app/work/kg")
    parser.add_argument("--work-dir", default="/app/work/kg")
    parser.add_argument("--export-dir", default="/app/output")
    parser.add_argument("--kg", default="/app/work/kg/candidate_kg.json")
    parser.add_argument("--corpus-index", default="/app/work/kg/corpus_index.json")
    parser.add_argument("--case", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--base-graph", default=None)
    parser.add_argument("--queries", default=None)
    args = parser.parse_args()

    if args.phase == "prep":
        return run_prep(Path(args.input_dir), Path(args.out_dir))
    return run_finish(
        kg_path=Path(args.kg),
        corpus_index=Path(args.corpus_index),
        work_dir=Path(args.work_dir),
        export_dir=Path(args.export_dir),
        case_path=Path(args.case) if args.case else None,
        result_path=Path(args.result) if args.result else None,
        base_graph=Path(args.base_graph) if args.base_graph else None,
        queries_file=Path(args.queries) if args.queries else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
