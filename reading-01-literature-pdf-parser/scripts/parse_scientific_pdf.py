#!/usr/bin/env python3
"""
parse_scientific_pdf.py (v3) — Single-command unified scientific PDF parsing orchestrator
for Reading 01 (Literature Document Parsing).

Runs in ONE turn to save agent tool calls and context budget:
  1. Auto-discovers PDF file(s) from --pdf or /input (case.json + *.pdf).
  2. Executes layout-aware multi-column parsing (pdf_layout_parser.py).
  3. Executes fast targeted-page table reconstruction (table_reconstructor.py).
  4. Executes quality-gated visual rendering & Tesseract OCR (ocr_and_render.py)
     ONLY when pages_needing_ocr, garbled regions, or unmatched table captions exist
     (or when --render-all-flagged is enabled).
  5. Writes a compact, high-signal `agent_digest.md` (~1-3 KB) summarizing document
     structure, TOC anchors, tables, equations, references, OCR alerts, and exact
     `output_contract` fields from case.json so the LLM avoids reading giant raw JSONs.
  6. Optionally mirrors clean companion artifacts into --export-dir (e.g. /app/output).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pdf_layout_parser  # type: ignore
import table_reconstructor  # type: ignore
import ocr_and_render  # type: ignore
import validate_contract  # type: ignore


def _sha256_short(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _discover_pdfs(explicit_pdf: Optional[str], input_dir: Optional[Path], case_data: Dict[str, Any]) -> List[Path]:
    if explicit_pdf:
        p = Path(explicit_pdf)
        return [p] if p.is_file() else []

    found: List[Path] = []
    seen: Set[Path] = set()

    def _add(cand: Path) -> None:
        if cand.is_file() and cand.suffix.lower() == ".pdf":
            rp = cand.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(cand)

    # Check paths declared in case.json first
    def _scan_obj(obj: Any) -> None:
        if isinstance(obj, str) and obj.lower().endswith(".pdf"):
            c = Path(obj)
            if c.is_file():
                _add(c)
            elif input_dir and (input_dir / obj).is_file():
                _add(input_dir / obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                _scan_obj(v)
        elif isinstance(obj, list):
            for it in obj:
                _scan_obj(it)

    _scan_obj(case_data)
    if input_dir and input_dir.is_dir():
        for p in sorted(input_dir.rglob("*.pdf")):
            _add(p)
    return found


def _build_agent_digest(
    pdf_path: Path,
    parsed: Dict[str, Any],
    tables: Optional[Dict[str, Any]],
    ocr: Optional[Dict[str, Any]],
    case_data: Dict[str, Any],
    work_dir: Path,
    elapsed_sec: float,
) -> str:
    meta = parsed.get("extraction_metadata", {})
    ds = parsed.get("document_structure", {})
    qa = parsed.get("quality_audit", {})
    contract_keys = sorted(validate_contract._extract_contract_keys(case_data)) if case_data else []

    lines: List[str] = [
        f"# Scientific PDF Parse Digest: `{pdf_path.name}`",
        f"- **Status**: `{parsed.get('status')}` | **Backend**: `{meta.get('backend')}` | **Pages**: `{meta.get('num_pages', 0)}` | **Health**: `{qa.get('overall_text_layer_health', 'unknown')}` | **Elapsed**: `{elapsed_sec:.2f}s`",
        f"- **SHA-256 (16)**: `{_sha256_short(pdf_path)}` | **Size**: `{pdf_path.stat().st_size}` bytes",
        f"- **Artifacts**: `{work_dir / 'reading_order.md'}`, `{work_dir / 'parsed_document.json'}`, `{work_dir / 'tables.json'}`",
    ]
    if case_data:
        cid = case_data.get("case_id") or case_data.get("id") or ""
        lines.append(f"- **Case ID**: `{cid}` | **Required `output_contract` fields**: `{contract_keys}`")

    if parsed.get("status") in ("refused", "unparseable"):
        lines.append(f"\n## Refusal / Error Details\n- Error code: `{parsed.get('error_code')}`\n- Message: {parsed.get('error_message')}")
        lines.append("- Action: Emit honest `result.json` with this status & error details. Do NOT fabricate content.")
        return "\n".join(lines) + "\n"

    # Metadata & Abstract
    title = ds.get("title") or {}
    lines.append("\n## Document Overview")
    lines.append(f"- **Title**: {title.get('text', '[Not detected]')} (p.{title.get('page', '?')}, `{title.get('block_id', '-')}`)")
    if ds.get("authors_affiliations"):
        auth_preview = " | ".join(a.get("text", "")[:120] for a in ds["authors_affiliations"][:2])
        lines.append(f"- **Authors/Affiliations**: {auth_preview}")
    if ds.get("abstract"):
        ab = ds["abstract"]
        abs_txt = ab.get("text", "") if isinstance(ab, dict) else (" ".join(a.get("text", "") if isinstance(a, dict) else str(a) for a in ab) if isinstance(ab, list) else str(ab))
        lines.append(f"- **Abstract (preview)**: {abs_txt[:420]}{'...' if len(abs_txt) > 420 else ''}")

    # Section TOC
    secs = ds.get("sections", [])
    lines.append(f"\n## Section Outline ({len(secs)} headings, {len(parsed.get('blocks', []))} body blocks, {len(ds.get('headers_footers', []))} headers/footers separated)")
    for s in secs[:40]:
        lines.append(f"- `[p.{s.get('page')} | {s.get('block_id')}]` {s.get('heading', '')[:110]}")
    if len(secs) > 40:
        lines.append(f"- ... ({len(secs) - 40} more headings in `parsed_document.json`)")

    # Tables
    tb_list = (tables or {}).get("tables", [])
    unmatched = (tables or {}).get("unmatched_table_captions", [])
    lines.append(f"\n## Tables ({len(tb_list)} extracted, {len(unmatched)} unmatched captions)")
    for tb in tb_list[:8]:
        cap = tb.get("caption") or "(no matched caption)"
        lines.append(
            f"### {tb['table_id']} — p.{tb['page_span']} ({tb['num_rows']}x{tb['num_cols']}, method={tb['extraction_method']}, cross_page={tb['is_cross_page']})"
        )
        lines.append(f"Caption: {cap[:180]}")
        md_lines = (tb.get("markdown") or "").splitlines()
        lines.extend(md_lines[:12])
        if len(md_lines) > 12:
            lines.append(f"... ({len(md_lines) - 12} more rows in `tables.json`)")
    if unmatched:
        lines.append("### Unmatched Table Captions (Inspect Rendered Image/Page)")
        for u in unmatched[:6]:
            lines.append(f"- `[p.{u['page']} | {u['block_id']}]` {u['caption'][:160]}")

    # Equations, Figures, Footnotes, References
    eqs = ds.get("equations", [])
    figs = ds.get("figures", [])
    fns = ds.get("footnotes", [])
    refs = ds.get("references", [])
    numbered_refs = sum(1 for r in refs if (r.get("text") or "").lstrip().startswith("["))
    ref_style = "numbered_[N]" if numbered_refs >= max(1, len(refs) // 2) else "author_year_or_mixed"
    total_chars = sum(len(b.get("text_normalized") or b.get("text") or "") for b in parsed.get("blocks", []))
    lines.append(
        f"\n## Structured Elements\n"
        f"- **Equations**: {len(eqs)} | **Figure captions**: {len(figs)} | **Footnotes**: {len(fns)} | **References**: {len(refs)} (`{ref_style}`) | **Body chars**: {total_chars}"
    )
    if eqs:
        for e in eqs[:10]:
            eq_txt = e.get("text_normalized") or e.get("text_verbatim") or e.get("text") or ""
            lines.append(f"  - Eq `[p.{e.get('page')} | {e.get('block_id')}]`: {eq_txt[:110]}")
    if figs:
        for fg in figs[:6]:
            fg_txt = fg.get("caption") or fg.get("text") or ""
            lines.append(f"  - Fig `[p.{fg.get('page')} | {fg.get('block_id')}]`: {fg_txt[:130]}")
    if refs:
        lines.append(f"  - First ref `[p.{refs[0].get('page')}]`: {(refs[0].get('text') or '')[:140]}")
        if len(refs) > 2:
            mid = refs[len(refs) // 2]
            lines.append(f"  - Mid ref `[p.{mid.get('page')}]`: {(mid.get('text') or '')[:140]}")
        if len(refs) > 1:
            lines.append(f"  - Last ref `[p.{refs[-1].get('page')}]`: {(refs[-1].get('text') or '')[:140]}")

    # Quality / OCR alerts
    ocr_pages = qa.get("pages_needing_ocr", [])
    vis_regs = qa.get("regions_for_visual_check", [])
    lines.append(f"\n## Quality Audit & OCR Alerts")
    lines.append(f"- Pages needing OCR: {[p['page'] for p in ocr_pages]} | Flagged regions (garble/eq/table): {len(vis_regs)}")
    if ocr:
        rendered_p = [p for p in ocr.get("rendered_pages", []) if p.get("rendered")]
        rendered_c = [c for c in ocr.get("rendered_crops", []) if c.get("rendered")]
        lines.append(f"- Rendered pages: {len(rendered_p)} | Rendered crops: {len(rendered_c)}")
        for p in rendered_p:
            if p.get("ocr"):
                o = p["ocr"]
                lines.append(f"  - Page {p['page']} OCR: status=`{o.get('status')}`, mean_conf=`{o.get('mean_confidence')}`, uncertain_tokens={len(o.get('uncertain_tokens') or [])}")

    digest_text = "\n".join(lines) + "\n"
    if len(digest_text.encode("utf-8")) > 3000:
        digest_text = digest_text[:2850] + "\n\n...(truncated cleanly to <=3 KB; read `reading_order.md` or `tables.json` for full detail)\n"
    return digest_text


def run_unified_pipeline(
    pdf_path: Path,
    out_dir: Path,
    case_path: Optional[Path] = None,
    export_dir: Optional[Path] = None,
    dpi: int = 220,
    no_ocr: bool = False,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    case_data: Dict[str, Any] = {}
    if case_path and case_path.is_file():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception:
            case_data = {}

    # Stage 1: Layout-aware extraction
    parsed = pdf_layout_parser.parse_pdf(pdf_path, out_dir)
    status = parsed.get("status", "unparseable")
    tables_res: Optional[Dict[str, Any]] = None
    ocr_res: Optional[Dict[str, Any]] = None

    if status not in ("refused", "unparseable"):
        # Stage 2: Targeted-page table reconstruction
        tables_res = table_reconstructor.extract_tables(pdf_path, out_dir / "parsed_document.json", out_dir)

        # Stage 3: Quality-gated rendering & OCR ONLY when needed
        qa = parsed.get("quality_audit", {})
        pages_needing_ocr = qa.get("pages_needing_ocr", [])
        unmatched_caps = (tables_res or {}).get("unmatched_table_captions", [])
        garble_regs = [r for r in qa.get("regions_for_visual_check", []) if r.get("reason") == "garbled_glyphs_or_cid"]

        if pages_needing_ocr or unmatched_caps or garble_regs:
            extra_pages = sorted({int(u["page"]) for u in unmatched_caps})
            ocr_res = ocr_and_render.run_visual_and_ocr(
                pdf_path=pdf_path,
                audit_path=out_dir / "quality_audit.json",
                out_dir=out_dir,
                dpi=dpi,
                explicit_pages=extra_pages if extra_pages else None,
                max_crops=8,
                run_ocr=not no_ocr,
            )

    elapsed = time.perf_counter() - t0
    digest_md = _build_agent_digest(pdf_path, parsed, tables_res, ocr_res, case_data, out_dir, elapsed)
    digest_path = out_dir / "agent_digest.md"
    digest_path.write_text(digest_md, encoding="utf-8")

    if export_dir and status not in ("refused", "unparseable"):
        export_dir.mkdir(parents=True, exist_ok=True)
        for fname in ("reading_order.md", "parsed_document.json", "tables.json"):
            src = out_dir / fname
            if src.is_file():
                shutil.copy2(src, export_dir / fname)

    return {
        "pdf": str(pdf_path),
        "status": status,
        "error_code": parsed.get("error_code"),
        "backend": parsed.get("extraction_metadata", {}).get("backend"),
        "num_pages": parsed.get("extraction_metadata", {}).get("num_pages", 0),
        "body_blocks": len(parsed.get("blocks", [])),
        "sections": len(parsed.get("document_structure", {}).get("sections", [])),
        "tables": (tables_res or {}).get("table_count", 0),
        "unmatched_table_captions": len((tables_res or {}).get("unmatched_table_captions", [])),
        "references": len(parsed.get("document_structure", {}).get("references", [])),
        "ocr_triggered": ocr_res is not None,
        "elapsed_sec": round(elapsed, 2),
        "digest_path": str(digest_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Single-command scientific PDF parsing orchestrator (v3).")
    parser.add_argument("--pdf", default=None, help="Explicit PDF file path")
    parser.add_argument("--input-dir", default=None, help="Input directory containing case.json and PDF(s)")
    parser.add_argument("--case", default=None, help="Optional case.json path")
    parser.add_argument("--out-dir", required=True, help="Work output directory (e.g. /app/work/parse)")
    parser.add_argument("--export-dir", default=None, help="Optional directory to mirror companion artifacts (e.g. /app/output)")
    parser.add_argument("--dpi", type=int, default=220, help="DPI when rendering flagged pages/crops")
    parser.add_argument("--no-ocr", action="store_true", help="Disable Tesseract OCR during visual fallback")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = Path(args.case) if args.case else ((in_dir / "case.json") if (in_dir and (in_dir / "case.json").is_file()) else None)
    case_data: Dict[str, Any] = {}
    if case_path and case_path.is_file():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception:
            case_data = {}

    pdfs = _discover_pdfs(args.pdf, in_dir, case_data)
    if not pdfs:
        print(json.dumps({"status": "unparseable", "error": "No PDF file found via --pdf or --input-dir"}, ensure_ascii=False, indent=2))
        return 2

    out_root = Path(args.out_dir)
    export_root = Path(args.export_dir) if args.export_dir else None
    summaries: List[Dict[str, Any]] = []
    worst_rc = 0
    for idx, pdf_p in enumerate(pdfs):
        sub_out = out_root if len(pdfs) == 1 else (out_root / f"doc_{idx + 1:02d}_{pdf_p.stem[:32]}")
        sub_exp = export_root if (export_root and len(pdfs) == 1) else ((export_root / f"doc_{idx + 1:02d}") if export_root else None)
        s = run_unified_pipeline(pdf_p, sub_out, case_path=case_path, export_dir=sub_exp, dpi=args.dpi, no_ocr=args.no_ocr)
        summaries.append(s)
        if s["status"] in ("refused", "unparseable"):
            worst_rc = 2

    print(json.dumps(summaries[0] if len(summaries) == 1 else {"documents": summaries}, ensure_ascii=False, indent=2))
    return worst_rc


if __name__ == "__main__":
    raise SystemExit(main())
