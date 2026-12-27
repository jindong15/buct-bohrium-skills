#!/usr/bin/env python3
"""
audit_pub_figure.py — Independent visual, vector SVG, 300-DPI PNG, caption,
and source-data reconciliation auditor for data-research-viz-pub (challenge-9562cc8d).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}


def _to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        x = float(v)
        return x if math.isfinite(x) else None
    s = str(v).strip()
    if s.lower() in MISSING_STRS:
        return None
    try:
        x = float(s.replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _read_png_info(png_path: Path) -> Tuple[int, int, Optional[float]]:
    data = png_path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a valid PNG signature.")
    w, h = struct.unpack(">II", data[16:24])
    dpi: Optional[float] = None
    idx = 8
    while idx + 8 <= len(data):
        length = struct.unpack(">I", data[idx : idx + 4])[0]
        ctype = data[idx + 4 : idx + 8]
        cdata = data[idx + 8 : idx + 8 + length]
        if ctype == b"pHYs" and len(cdata) == 9:
            ppux, ppuy, unit = struct.unpack(">IIB", cdata)
            if unit == 1:
                dpi = round(min(ppux, ppuy) * 0.0254, 1)
        idx += 12 + length
    return w, h, dpi


def _reload_source(meta: Dict[str, Any]) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    sp = Path(meta["source_path"])
    if meta.get("table_name"):
        conn = sqlite3.connect(f"file:{sp}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(f'PRAGMA table_info("{meta["table_name"]}");')
        cols = [r[1] for r in cur.fetchall()]
        cur.execute(f'SELECT * FROM "{meta["table_name"]}";')
        rows = cur.fetchall()
        conn.close()
        return cols, rows
    if meta.get("kind") == "xlsx" or sp.suffix.lower() == ".xlsx":
        from inspect_viz_case import read_xlsx_sheet
        return read_xlsx_sheet(sp)
    raw = sp.read_bytes().decode("utf-8-sig", errors="replace")
    rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=meta.get("delimiter", ",")) if any(c.strip() for c in r)]
    cols = [h.strip() for h in rows_raw[0]]
    rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[:len(cols)] for r in rows_raw[1:]]
    return cols, rows


def audit_figure(
    profile_path: Path,
    manifest_path: Path,
    svg_path: Path,
    png_path: Path,
    caption_path: Path,
    result_path: Path,
    case_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    raw_manifest = manifest_path.read_text(encoding="utf-8")
    if re.search(r"\b(?:NaN|Infinity|-Infinity)\b", raw_manifest):
        errors.append("figure_data_manifest.json contains non-standard NaN/Infinity tokens.")
    manifest = json.loads(raw_manifest)
    raw_res = result_path.read_text(encoding="utf-8")
    if re.search(r"\b(?:NaN|Infinity|-Infinity)\b", raw_res):
        errors.append("result.json contains non-standard NaN/Infinity tokens.")
    res = json.loads(raw_res)
    caption = caption_path.read_text(encoding="utf-8")

    # 1. Vector SVG check
    if not svg_path.is_file():
        errors.append(f"Missing vector SVG: {svg_path}")
    else:
        try:
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
            if "image" in tags:
                errors.append("figure_main.svg embeds raster <image> element instead of pure vector primitives.")
            if "text" not in tags:
                errors.append("figure_main.svg has zero editable <text> elements.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML: {exc}")

    # 2. 300-DPI PNG check
    png_info: Dict[str, Any] = {}
    if not png_path.is_file():
        errors.append(f"Missing publication PNG: {png_path}")
    else:
        try:
            w, h, dpi = _read_png_info(png_path)
            png_info = {"width": w, "height": h, "dpi": dpi}
            if w < 800 or h < 500:
                errors.append(f"PNG pixel dimensions too small ({w}x{h}); expected >= 800x500 for publication.")
            if dpi is not None and dpi < 299.0:
                errors.append(f"PNG DPI metadata is {dpi} (< 300 DPI).")
        except Exception as exc:
            errors.append(f"Invalid PNG file: {exc}")

    # 3. Caption completeness
    for token_name, pattern in (
        ("sample_size_n", r"\bn\s*="),
        ("error_bar_or_fit_definition", r"95%\s*CI|confidence interval|OLS|SD|IQR"),
        ("colorblind_palette", r"Okabe-Ito|colorblind|色盲"),
        ("rejected_alternatives", r"Rejected|拒绝"),
    ):
        if not re.search(pattern, caption, re.IGNORECASE):
            errors.append(f"figure_caption.md missing required element: {token_name}")

    # 4. Raw input SHA-256 immutability + reconcile plotted aggregates back to raw source data
    try:
        import hashlib
        sm = manifest["source_meta"]
        sp = Path(sm["source_path"])
        if sm.get("sha256") and sp.is_file():
            h = hashlib.sha256()
            with sp.open("rb") as fh:
                for ch in iter(lambda: fh.read(65536), b""):
                    h.update(ch)
            if h.hexdigest() != sm["sha256"]:
                errors.append(f"Raw source file mutated (SHA-256 mismatch): {sm.get('source_file')}")
        cols, rows = _reload_source(sm)
        col_idx = {c: i for i, c in enumerate(cols)}
        if manifest["chart_type"] == "grouped_comparison":
            gi, yi = col_idx[manifest["group_col"]], col_idx[manifest["y_col"]]
            grouped: Dict[str, List[float]] = {}
            for r in rows:
                gv = "" if r[gi] is None else str(r[gi]).strip()
                yv = _to_float(r[yi])
                if gv and yv is not None:
                    grouped.setdefault(gv, []).append(yv)
            for item in manifest["plotted_aggregates"]:
                vals = grouped.get(item["group"], [])
                if len(vals) != int(item["n"]):
                    errors.append(f"Data fidelity mismatch for group '{item['group']}': plotted n={item['n']} != source n={len(vals)}.")
                elif vals:
                    src_mean = sum(vals) / len(vals)
                    if abs(src_mean - float(item["mean"])) > 1e-4:
                        errors.append(f"Mean mismatch for group '{item['group']}': plotted={item['mean']} vs source={src_mean:.6f}.")
        else:
            xi, yi = col_idx[manifest["x_col"]], col_idx[manifest["y_col"]]
            xs, ys = [], []
            for r in rows:
                vx, vy = _to_float(r[xi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            agg = manifest["plotted_aggregates"]
            if len(xs) != int(agg.get("n", -1)):
                errors.append(f"Scatter n mismatch: plotted={agg.get('n')} != source={len(xs)}.")
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            syy = sum((y - my) ** 2 for y in ys)
            sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            src_r = sxy / math.sqrt(max(1e-12, sxx * syy))
            if abs(src_r - float(agg.get("pearson_r", 999))) > 1e-4:
                errors.append(f"Pearson r mismatch: plotted={agg.get('pearson_r')} vs source={src_r:.6f}.")
    except Exception as exc:
        errors.append(f"Failed source-data reconciliation: {exc}")

    # 5. Harbor result.json & output_contract check
    exp_cid = str(profile.get("case_id") or "")
    if case_path and case_path.is_file():
        cdata = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cdata.get("case_id") or cdata.get("id") or exp_cid)
    if exp_cid and str(res.get("case_id") or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{res.get('case_id')}' != '{exp_cid}'.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in profile.get("output_contract_keys") or []:
        if ck not in res:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    return {
        "passed": len(errors) == 0,
        "png_info": png_info,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit publication figure SVG, 300-DPI PNG, caption & data fidelity.")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--svg", required=True)
    parser.add_argument("--png", required=True)
    parser.add_argument("--caption", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()

    rep = audit_figure(
        Path(args.profile),
        Path(args.manifest),
        Path(args.svg),
        Path(args.png),
        Path(args.caption),
        Path(args.result),
        Path(args.case) if args.case else None,
    )
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
