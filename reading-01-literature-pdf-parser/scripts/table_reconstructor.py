#!/usr/bin/env python3
"""
table_reconstructor.py — Complex scientific table extractor & cross-page stitcher.

Specifically engineered for real scientific PDFs:
  - Handles full-grid ruled tables AND academic three-line (booktabs) tables
    via dual strategy (lines+lines AND horizontal=lines + vertical=text).
  - Reconstructs multi-level headers and merged cells (colspan/rowspan) into
    structured JSON, clean Markdown, and semantic HTML.
  - Detects and stitches cross-page continued tables while preserving per-row
    page provenance.
  - Links extracted tables to nearest Table captions from parsed_document.json.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


CONTINUED_RE = re.compile(r"\(\s*(?:cont(?:inued|\.)?|续|续表)\s*\)|续表", re.IGNORECASE)
TABLE_NUM_RE = re.compile(r"(?:Tab(?:le)?\.?|TABLE|表|附表)\s*([A-Za-z]?\d+(?:[.\-]\d+)?)", re.IGNORECASE)


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+", " ", s)
    return "\n".join(ln.strip() for ln in s.splitlines()).strip()


def _bbox_iou(a: List[float], b: List[float]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    if inter <= 0:
        return 0.0
    area_a = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (area_a + area_b - inter)


def _is_plausible_table(rows: List[List[str]]) -> bool:
    if len(rows) < 2:
        return False
    max_cols = max((len(r) for r in rows), default=0)
    if max_cols < 2:
        return False
    non_empty_cells = sum(1 for r in rows for c in r if c.strip())
    total_cells = len(rows) * max_cols
    if non_empty_cells < 4 or non_empty_cells / max(1, total_cells) < 0.20:
        return False
    # Reject prose paragraphs accidentally split into 2 columns with huge cell strings
    avg_len = sum(len(c) for r in rows for c in r if c.strip()) / max(1, non_empty_cells)
    if max_cols == 2 and len(rows) <= 3 and avg_len > 140:
        return False
    return True


def _normalize_grid(raw_rows: List[List[Any]]) -> List[List[str]]:
    cleaned = [[_clean_cell(c) for c in (r or [])] for r in raw_rows]
    # Drop completely empty rows
    cleaned = [r for r in cleaned if any(c for c in r)]
    if not cleaned:
        return []
    width = max(len(r) for r in cleaned)
    padded = [r + [""] * (width - len(r)) for r in cleaned]
    # Drop completely empty columns
    keep_cols = [c for c in range(width) if any(row[c] for row in padded)]
    if not keep_cols:
        return []
    return [[row[c] for c in keep_cols] for row in padded]


def _detect_header_depth_and_spans(grid: List[List[str]]) -> Tuple[int, List[Dict[str, Any]]]:
    """
    Estimate header row count (1 or 2 for multi-level headers) and infer
    horizontal/vertical merged cells when adjacent cells are empty in header/stub bands.
    """
    if len(grid) < 2:
        return 1, []
    num_cols = len(grid[0])
    num_re = re.compile(r"^[-+]?\d+(?:[.,]\d+)?(?:\s*[±%eE×x^/-].*)?$")

    def numeric_ratio(row: List[str]) -> float:
        non_empty = [c for c in row if c]
        if not non_empty:
            return 0.0
        return sum(1 for c in non_empty if num_re.match(c)) / len(non_empty)

    header_rows = 1
    if len(grid) >= 3:
        # Multi-level header heuristic: row 0 has empty horizontal spans AND row 1 is also mostly non-numeric
        r0_empty = sum(1 for c in grid[0] if not c)
        if r0_empty >= 1 and numeric_ratio(grid[0]) < 0.25 and numeric_ratio(grid[1]) < 0.25 and numeric_ratio(grid[2]) >= 0.30:
            header_rows = 2

    merged_cells: List[Dict[str, Any]] = []
    # Horizontal span inference inside header rows
    for r in range(header_rows):
        c = 0
        while c < num_cols:
            if grid[r][c]:
                span = 1
                while c + span < num_cols and not grid[r][c + span]:
                    # Only treat as colspan if next row has distinct sub-headers or data below
                    if r + 1 < len(grid) and (grid[r + 1][c + span] or header_rows == 1):
                        span += 1
                    else:
                        break
                if span > 1:
                    merged_cells.append({
                        "row": r,
                        "col": c,
                        "rowspan": 1,
                        "colspan": span,
                        "text": grid[r][c],
                        "inferred": True,
                    })
                c += span
            else:
                c += 1

    # Vertical span inference in first stub column (grouping column)
    r = header_rows
    while r < len(grid):
        if grid[r][0]:
            span = 1
            while r + span < len(grid) and not grid[r + span][0] and any(grid[r + span][1:]):
                span += 1
            if span > 1:
                merged_cells.append({
                    "row": r,
                    "col": 0,
                    "rowspan": span,
                    "colspan": 1,
                    "text": grid[r][0],
                    "inferred": True,
                })
            r += span
        else:
            r += 1

    return header_rows, merged_cells


def _grid_to_markdown(grid: List[List[str]], header_rows: int) -> str:
    if not grid:
        return ""
    num_cols = len(grid[0])
    # Flatten multi-level headers with " / " for Markdown compatibility
    headers = []
    for c in range(num_cols):
        parts = []
        for r in range(header_rows):
            val = grid[r][c]
            if not val and r == 0:
                # Inherit left spanning header for readability
                for left in range(c - 1, -1, -1):
                    if grid[r][left]:
                        val = grid[r][left]
                        break
            if val and (not parts or parts[-1] != val):
                parts.append(val)
        headers.append(" / ".join(parts).replace("|", r"\|").replace("\n", " "))

    md_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * num_cols) + " |",
    ]
    for row in grid[header_rows:]:
        escaped = [cell.replace("|", r"\|").replace("\n", "<br>") for cell in row]
        md_lines.append("| " + " | ".join(escaped) + " |")
    return "\n".join(md_lines)


def _grid_to_html(grid: List[List[str]], header_rows: int, merged_cells: List[Dict[str, Any]]) -> str:
    if not grid:
        return ""
    span_map = {(m["row"], m["col"]): (m["rowspan"], m["colspan"]) for m in merged_cells}
    covered = set()
    for (r, c), (rs, cs) in span_map.items():
        for dr in range(rs):
            for dc in range(cs):
                if dr != 0 or dc != 0:
                    covered.add((r + dr, c + dc))

    out = ["<table>"]
    if header_rows > 0:
        out.append("  <thead>")
        for r in range(header_rows):
            out.append("    <tr>")
            for c, val in enumerate(grid[r]):
                if (r, c) in covered:
                    continue
                rs, cs = span_map.get((r, c), (1, 1))
                attrs = ""
                if rs > 1:
                    attrs += f' rowspan="{rs}"'
                if cs > 1:
                    attrs += f' colspan="{cs}"'
                out.append(f"      <th{attrs}>{html.escape(val)}</th>")
            out.append("    </tr>")
        out.append("  </thead>")

    out.append("  <tbody>")
    for r in range(header_rows, len(grid)):
        out.append("    <tr>")
        for c, val in enumerate(grid[r]):
            if (r, c) in covered:
                continue
            rs, cs = span_map.get((r, c), (1, 1))
            attrs = ""
            if rs > 1:
                attrs += f' rowspan="{rs}"'
            if cs > 1:
                attrs += f' colspan="{cs}"'
            out.append(f"      <td{attrs}>{html.escape(val)}</td>")
        out.append("    </tr>")
    out.append("  </tbody>")
    out.append("</table>")
    return "\n".join(out)


def _select_candidate_pages(pdf_path: Path, parsed_doc: Optional[Dict[str, Any]], total_pages: int) -> Optional[Set[int]]:
    """
    Pick only pages likely to contain real tables to avoid slow full-document pdfplumber
    sweeps on 15-50 page scientific PDFs (saves runtime & prevents chemical-scheme noise).
    Short PDFs (<= 6 pages) return None (scan all pages); longer PDFs return caption pages
    (+1 for cross-page continuation) plus pages with >= 3 horizontal rules.
    """
    if total_pages <= 6:
        return None

    cand: Set[int] = set()
    if parsed_doc:
        for cap in parsed_doc.get("document_structure", {}).get("table_captions", []):
            p = int(cap.get("page", 0))
            if 1 <= p <= total_pages:
                cand.add(p)
                if p + 1 <= total_pages:
                    cand.add(p + 1)

    has_fitz = importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None
    if not has_fitz:
        # Let pdfplumber loop do fast per-page line-count pre-check
        return None

    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        if not doc.needs_pass:
            for p_idx in range(len(doc)):
                p_num = p_idx + 1
                if p_num in cand:
                    continue
                page = doc[p_idx]
                pw = max(1.0, float(page.rect.width))
                h_rules = 0
                for d in page.get_drawings():
                    r = d.get("rect")
                    if r is None:
                        continue
                    w = float(r.x1 - r.x0)
                    h = float(r.y1 - r.y0)
                    if w >= pw * 0.25 and h <= 3.0:
                        h_rules += 1
                if h_rules >= 3:
                    cand.add(p_num)
        doc.close()
    except Exception:
        return None

    return cand


def _extract_tables_pdfplumber(pdf_path: Path, parsed_doc: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    import pdfplumber  # type: ignore

    extracted: List[Dict[str, Any]] = []
    strategies = [
        ("ruled_lines", {"vertical_strategy": "lines", "horizontal_strategy": "lines"}),
        # Academic three-line (booktabs) tables have horizontal rules but no vertical rules
        ("booktabs_hybrid", {
            "vertical_strategy": "text",
            "horizontal_strategy": "lines",
            "snap_tolerance": 3,
            "intersection_tolerance": 5,
        }),
    ]
    caption_pages = {
        int(c.get("page", 0))
        for c in (parsed_doc or {}).get("document_structure", {}).get("table_captions", [])
    }

    with pdfplumber.open(str(pdf_path)) as pdf:
        total_pages = len(pdf.pages)
        candidate_pages = _select_candidate_pages(pdf_path, parsed_doc, total_pages)
        for p_idx, page in enumerate(pdf.pages, start=1):
            if candidate_pages is not None and p_idx not in candidate_pages:
                continue
            if candidate_pages is None and total_pages > 6 and p_idx not in caption_pages:
                if len(getattr(page, "lines", []) or []) + len(getattr(page, "rects", []) or []) < 3:
                    continue
            page_tables: List[Dict[str, Any]] = []
            for strat_name, settings in strategies:
                # Only run booktabs_hybrid on pages that either have horizontal lines or a table caption
                if strat_name == "booktabs_hybrid" and p_idx not in caption_pages:
                    if len(getattr(page, "lines", []) or []) + len(getattr(page, "rects", []) or []) < 3:
                        continue
                try:
                    found = page.find_tables(table_settings=settings) or []
                except Exception:
                    continue
                for tb in found:
                    bbox = [round(float(x), 2) for x in tb.bbox]
                    # Deduplicate overlapping tables already captured by higher-precision ruled strategy
                    if any(_bbox_iou(bbox, prev["bbox"]) >= 0.50 for prev in page_tables):
                        continue
                    grid = _normalize_grid(tb.extract() or [])
                    if not _is_plausible_table(grid):
                        continue
                    # Reject chemical-scheme/diagram fragments on non-caption pages with mostly tiny symbols
                    if strat_name == "booktabs_hybrid" and p_idx not in caption_pages:
                        cells = [c for r in grid for c in r if c.strip()]
                        short_ratio = sum(1 for c in cells if len(c) <= 2) / max(1, len(cells))
                        if short_ratio > 0.65:
                            continue
                    page_tables.append({
                        "page": p_idx,
                        "bbox": bbox,
                        "extraction_method": f"pdfplumber:{strat_name}",
                        "grid": grid,
                    })
            page_tables.sort(key=lambda t: (t["bbox"][1], t["bbox"][0]))
            extracted.extend(page_tables)
    return extracted


def _extract_tables_fitz(pdf_path: Path) -> List[Dict[str, Any]]:
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        import fitz  # type: ignore

    extracted: List[Dict[str, Any]] = []
    doc = fitz.open(str(pdf_path))
    if doc.needs_pass:
        doc.close()
        return []
    for p_idx in range(len(doc)):
        page = doc[p_idx]
        if not hasattr(page, "find_tables"):
            continue
        try:
            finder = page.find_tables()
            tables = getattr(finder, "tables", []) or []
        except Exception:
            continue
        for tb in tables:
            bbox = [round(float(x), 2) for x in tb.bbox]
            grid = _normalize_grid(tb.extract() or [])
            if not _is_plausible_table(grid):
                continue
            extracted.append({
                "page": p_idx + 1,
                "bbox": bbox,
                "extraction_method": "fitz:find_tables",
                "grid": grid,
            })
    doc.close()
    return extracted


def _extract_tables_from_parsed_text_fallback(parsed_doc: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Lightweight fallback when neither pdfplumber nor fitz is available: detects
    aligned multi-column tabular blocks (2+ spaces or tabs separating >=3 columns across >=2 lines).
    """
    if not parsed_doc:
        return []
    extracted: List[Dict[str, Any]] = []
    for b in parsed_doc.get("blocks", []):
        lines = [ln for ln in b.get("text_verbatim", "").splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        split_rows = [re.split(r"\t+|\s{2,}", ln.strip()) for ln in lines]
        col_counts = [len(r) for r in split_rows]
        if min(col_counts) >= 2 and max(col_counts) >= 3 and (max(col_counts) - min(col_counts)) <= 1:
            grid = _normalize_grid(split_rows)
            if _is_plausible_table(grid):
                extracted.append({
                    "page": b["page"],
                    "bbox": b.get("bbox"),
                    "extraction_method": "text_column_heuristic",
                    "grid": grid,
                })
    return extracted


def _attach_captions(tables: List[Dict[str, Any]], parsed_doc: Optional[Dict[str, Any]]) -> None:
    if not parsed_doc:
        return
    captions = parsed_doc.get("document_structure", {}).get("table_captions", [])
    for tb in tables:
        same_page = [c for c in captions if c["page"] == tb["page"]]
        if not same_page:
            tb["caption"] = None
            tb["table_label"] = None
            continue
        best = None
        best_dist = 1e9
        for c in same_page:
            if tb.get("bbox") and c.get("bbox"):
                # Distance between caption bottom and table top (or table bottom and caption top)
                d_above = abs(tb["bbox"][1] - c["bbox"][3])
                d_below = abs(c["bbox"][1] - tb["bbox"][3])
                d = min(d_above, d_below)
            else:
                d = 100.0
            if d < best_dist:
                best_dist = d
                best = c
        if best and best_dist <= 160.0:
            tb["caption"] = best["caption"]
            tb["caption_block_id"] = best["block_id"]
            m = TABLE_NUM_RE.search(best["caption"])
            tb["table_label"] = m.group(1) if m else None
        else:
            tb["caption"] = None
            tb["table_label"] = None


def _stitch_cross_page_tables(tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Merge consecutive-page tables that represent a single continued table
    (explicit '(continued)' caption with same label, OR matching column count + header/x-span on next page top).
    """
    if not tables:
        return []
    stitched: List[Dict[str, Any]] = []
    for tb in tables:
        grid = tb["grid"]
        row_pages = [tb["page"]] * len(grid)
        entry = {
            **tb,
            "page_span": [tb["page"]],
            "bboxes_by_page": [{"page": tb["page"], "bbox": tb.get("bbox")}],
            "row_pages": row_pages,
            "is_cross_page": False,
        }
        if stitched:
            prev = stitched[-1]
            prev_last_page = prev["page_span"][-1]
            same_col_count = len(prev["grid"][0]) == len(grid[0])
            is_next_page = tb["page"] == prev_last_page + 1

            same_continued_label = (
                is_next_page
                and tb.get("caption")
                and CONTINUED_RE.search(tb["caption"])
                and (not prev.get("table_label") or not tb.get("table_label") or prev["table_label"] == tb["table_label"])
            )
            repeated_header_top = (
                is_next_page
                and same_col_count
                and tb.get("caption") is None
                and tb.get("bbox") is not None
                and tb["bbox"][1] <= 200.0
                and prev["grid"][0] == grid[0]
            )

            if (same_continued_label and same_col_count) or repeated_header_top:
                # Skip repeated header row if identical to previous table's header
                rows_to_append = grid[1:] if grid[0] == prev["grid"][0] else grid
                prev["grid"].extend(rows_to_append)
                prev["row_pages"].extend([tb["page"]] * len(rows_to_append))
                prev["page_span"].append(tb["page"])
                prev["bboxes_by_page"].append({"page": tb["page"], "bbox": tb.get("bbox")})
                prev["is_cross_page"] = True
                continue

        stitched.append(entry)
    return stitched


def extract_tables(pdf_path: Path, parsed_doc_path: Optional[Path], out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    parsed_doc = None
    if parsed_doc_path and parsed_doc_path.is_file():
        parsed_doc = json.loads(parsed_doc_path.read_text(encoding="utf-8"))

    raw_tables: List[Dict[str, Any]] = []
    backend_used = "none"

    if importlib.util.find_spec("pdfplumber") is not None:
        try:
            raw_tables = _extract_tables_pdfplumber(pdf_path, parsed_doc)
            backend_used = "pdfplumber"
        except Exception:
            raw_tables = []

    if not raw_tables and (importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None):
        try:
            raw_tables = _extract_tables_fitz(pdf_path)
            backend_used = "fitz"
        except Exception:
            raw_tables = []

    if not raw_tables:
        raw_tables = _extract_tables_from_parsed_text_fallback(parsed_doc)
        backend_used = "text_column_heuristic" if raw_tables else backend_used

    _attach_captions(raw_tables, parsed_doc)
    stitched = _stitch_cross_page_tables(raw_tables)

    final_tables: List[Dict[str, Any]] = []
    for idx, tb in enumerate(stitched, start=1):
        grid = tb["grid"]
        header_depth, merged_cells = _detect_header_depth_and_spans(grid)
        headers = grid[:header_depth]
        data_rows = grid[header_depth:]
        row_pages = tb["row_pages"][header_depth:]

        final_tables.append({
            "table_id": f"table_{idx:02d}",
            "table_label": tb.get("table_label"),
            "caption": tb.get("caption"),
            "caption_block_id": tb.get("caption_block_id"),
            "page": tb["page_span"][0],
            "page_span": tb["page_span"],
            "is_cross_page": tb["is_cross_page"],
            "bbox": tb.get("bbox"),
            "bboxes_by_page": tb["bboxes_by_page"],
            "extraction_method": tb["extraction_method"],
            "num_rows": len(grid),
            "num_cols": len(grid[0]),
            "header_row_count": header_depth,
            "headers": headers,
            "rows": [
                {"row_index": r_i + 1, "page": row_pages[r_i], "cells": r_vals}
                for r_i, r_vals in enumerate(data_rows)
            ],
            "merged_cells": merged_cells,
            "markdown": _grid_to_markdown(grid, header_depth),
            "html": _grid_to_html(grid, header_depth, merged_cells),
        })

    # Detect caption-vs-extraction mismatch (possible image-based tables needing OCR/visual inspection)
    caption_count = len((parsed_doc or {}).get("document_structure", {}).get("table_captions", []))
    unmatched_captions = []
    matched_cap_ids = {t.get("caption_block_id") for t in final_tables if t.get("caption_block_id")}
    for cap in (parsed_doc or {}).get("document_structure", {}).get("table_captions", []):
        if cap["block_id"] not in matched_cap_ids:
            unmatched_captions.append({
                "page": cap["page"],
                "block_id": cap["block_id"],
                "bbox": cap.get("bbox"),
                "caption": cap["caption"],
                "note": "Table caption detected without vector/text grid; may be an image-based or borderless table requiring rendered visual inspection.",
            })

    result = {
        "source_pdf": str(pdf_path),
        "backend_used": backend_used,
        "table_count": len(final_tables),
        "caption_count_in_doc": caption_count,
        "unmatched_table_captions": unmatched_captions,
        "tables": final_tables,
    }

    (out_dir / "tables.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract complex and cross-page scientific PDF tables.")
    parser.add_argument("--pdf", required=True, help="Input PDF path")
    parser.add_argument("--parsed-doc", default=None, help="Optional parsed_document.json from pdf_layout_parser.py")
    parser.add_argument("--out-dir", required=True, help="Output work directory")
    args = parser.parse_args()

    res = extract_tables(
        Path(args.pdf),
        Path(args.parsed_doc) if args.parsed_doc else None,
        Path(args.out_dir),
    )
    print(json.dumps({
        "backend_used": res["backend_used"],
        "table_count": res["table_count"],
        "cross_page_tables": sum(1 for t in res["tables"] if t["is_cross_page"]),
        "unmatched_table_captions": len(res["unmatched_table_captions"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
