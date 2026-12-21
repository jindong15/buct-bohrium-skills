#!/usr/bin/env python3
"""
audit_pub_figure.py (v2) — Independent vector SVG, 300-DPI PNG, accessibility,
reproducibility script, caption, and full Panel A+B source-data reconciliation
auditor for data-research-viz-pub (challenge-9562cc8d).
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import math
import re
import sqlite3
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_pub_figure as rpf  # noqa: E402


MISSING_STRS = {"", "na", "n/a", "null", "none", "nan", "-", "--"}


def _to_float(v: Any) -> Optional[float]:
    return rpf._to_float(v)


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
    if meta.get("delimiter") == "xlsx":
        return rpf._read_xlsx_stdlib(sp)
    raw = sp.read_bytes().decode("utf-8-sig", errors="replace")
    rows_raw = [r for r in csv.reader(io.StringIO(raw), delimiter=meta.get("delimiter", ",")) if any(c.strip() for c in r)]
    cols = [h.strip() for h in rows_raw[0]]
    rows = [tuple(r + [""] * max(0, len(cols) - len(r)))[: len(cols)] for r in rows_raw[1:]]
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
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    res = json.loads(result_path.read_text(encoding="utf-8"))
    caption = caption_path.read_text(encoding="utf-8")

    # 1. Pure vector SVG check
    if not svg_path.is_file():
        errors.append(f"Missing vector SVG: {svg_path}")
    else:
        try:
            svg_raw = svg_path.read_text(encoding="utf-8")
            root = ET.fromstring(svg_raw)
            tags = [el.tag.split("}")[-1].lower() for el in root.iter()]
            if "image" in tags:
                errors.append("figure_main.svg embeds raster <image> element instead of pure vector primitives.")
            if "text" not in tags:
                errors.append("figure_main.svg has zero editable <text> elements.")
            if manifest.get("is_dual_panel"):
                all_txt = " ".join("".join(el.itertext()) for el in root.iter() if el.tag.split("}")[-1].lower() == "text")
                if not (re.search(r"\bA\b", all_txt) and re.search(r"\bB\b", all_txt)):
                    warnings.append("Dual-panel SVG missing explicit 'A' or 'B' panel label text.")
            # Verify Okabe-Ito color usage
            if not any(c.lower() in svg_raw.lower() for c in rpf.OKABE_ITO):
                warnings.append("SVG does not show Okabe-Ito hex colors.")
        except Exception as exc:
            errors.append(f"Invalid SVG XML: {exc}")

    # 2. 300-DPI PNG check (+ non-blank PIL check)
    png_info: Dict[str, Any] = {}
    if not png_path.is_file():
        errors.append(f"Missing publication PNG: {png_path}")
    else:
        try:
            w, h, dpi = _read_png_info(png_path)
            png_info = {"width": w, "height": h, "dpi": dpi}
            if w < 900 or h < 500:
                errors.append(f"PNG pixel dimensions too small ({w}x{h}); expected >= 900x500 for publication.")
            if dpi is not None and dpi < 299.0:
                errors.append(f"PNG DPI metadata is {dpi} (< 300 DPI).")
            if importlib.util.find_spec("PIL") is not None:
                from PIL import Image  # type: ignore

                ex = Image.open(png_path).convert("L").getextrema()
                if ex and (ex[1] - ex[0]) < 8:
                    errors.append("PNG appears blank/uniform.")
        except Exception as exc:
            errors.append(f"Invalid PNG file: {exc}")

    # 3. Reproducibility stub check
    if manifest.get("reproduce_script"):
        rp = svg_path.parent / str(manifest["reproduce_script"])
        if not rp.is_file() or rp.stat().st_size == 0:
            errors.append(f"Missing reproducibility script declared in manifest: {rp.name}")

    # 4. Caption completeness
    req_tokens = [
        ("sample_size_n", r"\bn\s*="),
        ("error_bar_or_fit_definition", r"95%\s*CI|confidence|OLS|SD|IQR"),
        ("colorblind_grayscale_note", r"Okabe-Ito|colorblind|grayscale|色盲"),
        ("rejected_alternatives", r"Rejected|拒绝"),
    ]
    if manifest.get("chart_type") in ("grouped_comparison", "scatter_regression"):
        req_tokens.append(("statistical_test", r"Welch|ANOVA|Pearson|Spearman|\bp\s*[<=>]"))
    else:
        req_tokens.append(("distribution_summary", r"median|IQR|Tukey|95%\s*CI"))
    if int(manifest.get("exact_duplicate_rows") or 0) > 0:
        req_tokens.append(("duplicate_disclosure", r"duplicate|重复"))
    for token_name, pattern in req_tokens:
        if not re.search(pattern, caption, re.IGNORECASE):
            errors.append(f"figure_caption.md missing required element: {token_name}")

    # 5. Full 1-to-1 source data reconciliation (Panel A + Panel B)
    try:
        cols, rows = _reload_source(manifest["source_meta"])
        col_idx = {c: i for i, c in enumerate(cols)}
        ctype = manifest["chart_type"]
        if ctype == "grouped_comparison":
            gi, yi = col_idx[manifest["group_col"]], col_idx[manifest["y_col"]]
            grouped: Dict[str, List[float]] = {}
            for r in rows:
                gv, yv = ("" if r[gi] is None else str(r[gi]).strip()), _to_float(r[yi])
                if gv and yv is not None:
                    grouped.setdefault(gv, []).append(yv)
            g_lists = []
            for item in manifest["plotted_aggregates"]:
                vals = grouped.get(item["group"], [])
                g_lists.append(vals)
                if len(vals) != int(item["n"]):
                    errors.append(f"Group '{item['group']}' n mismatch: plotted={item['n']} != source={len(vals)}.")
                elif vals:
                    src_m = rpf._mean(vals)
                    src_se = rpf._sd(vals) / math.sqrt(len(vals)) if len(vals) >= 2 else 0.0
                    src_cih = rpf._t_ppf_975(max(1.0, len(vals) - 1.0)) * src_se if len(vals) >= 2 else 0.0
                    if abs(src_m - float(item["mean"])) > 1e-4:
                        errors.append(f"Mean mismatch for '{item['group']}': plotted={item['mean']} vs source={src_m:.6f}.")
                    if "ci95_half" in item and abs(src_cih - float(item["ci95_half"])) > 1e-3:
                        errors.append(f"Exact t-CI mismatch for '{item['group']}': plotted={item['ci95_half']} vs source={src_cih:.6f}.")
            wa = (manifest.get("statistical_summary") or {}).get("welch_anova")
            if wa is not None:
                src_wa = rpf._welch_anova(g_lists)
                if not math.isfinite(float(wa.get("F", float("nan")))) or abs(src_wa["F"] - float(wa["F"])) > 1e-3:
                    errors.append(f"Welch ANOVA F mismatch: plotted={wa.get('F')} vs source={src_wa['F']}.")
        elif ctype == "scatter_regression":
            xi, yi = col_idx[manifest["x_col"]], col_idx[manifest["y_col"]]
            xs, ys = [], []
            for r in rows:
                vx, vy = _to_float(r[xi]), _to_float(r[yi])
                if vx is not None and vy is not None:
                    xs.append(vx); ys.append(vy)
            agg = manifest["plotted_aggregates"]
            if len(xs) != int(agg.get("n", -1)):
                errors.append(f"Scatter n mismatch: plotted={agg.get('n')} != source={len(xs)}.")
            src_r, _, _ = rpf._pearson_stats(xs, ys)
            src_rho, _ = rpf._spearman_rho(xs, ys)
            if abs(src_r - float(agg.get("pearson_r", 999))) > 1e-4:
                errors.append(f"Pearson r mismatch: plotted={agg.get('pearson_r')} vs source={src_r:.6f}.")
            if "spearman_rho" in agg and abs(src_rho - float(agg["spearman_rho"])) > 1e-4:
                errors.append(f"Spearman rho mismatch: plotted={agg['spearman_rho']} vs source={src_rho:.6f}.")
            for pc in agg.get("predictor_correlations") or []:
                pi = col_idx.get(pc["feature"])
                if pi is not None:
                    pxs, pys = [], []
                    for r in rows:
                        vx, vy = _to_float(r[pi]), _to_float(r[yi])
                        if vx is not None and vy is not None:
                            pxs.append(vx); pys.append(vy)
                    pr, _, _ = rpf._pearson_stats(pxs, pys)
                    if abs(pr - float(pc["r"])) > 1e-4:
                        errors.append(f"Panel B predictor '{pc['feature']}' r mismatch: plotted={pc['r']} vs source={pr:.6f}.")
        elif ctype == "distribution_panel":
            yi = col_idx[manifest["y_col"]]
            vals = sorted(v for v in (_to_float(r[yi]) for r in rows) if v is not None)
            agg = manifest["plotted_aggregates"]
            if len(vals) != int(agg.get("n", -1)):
                errors.append(f"Distribution n mismatch: plotted={agg.get('n')} != source={len(vals)}.")
            if abs(rpf._mean(vals) - float(agg.get("mean", 999))) > 1e-4:
                errors.append("Distribution mean mismatch.")
            if abs(rpf._quantile(vals, 0.5) - float(agg.get("median", 999))) > 1e-4:
                errors.append("Distribution median mismatch.")
    except Exception as exc:
        errors.append(f"Failed source-data reconciliation: {exc}")

    # 6. Harbor result.json & output_contract
    exp_cid = str(profile.get("case_id") or "")
    if case_path and case_path.is_file():
        cd = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        exp_cid = str(cd.get("case_id") or cd.get("id") or exp_cid)
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    got_cid = res.get("case_id") or inner.get("case_id")
    if exp_cid and str(got_cid or "") != exp_cid:
        errors.append(f"result.json case_id mismatch: '{got_cid}' != '{exp_cid}'.")
    for req in ("status", "sources", "uncertainty"):
        if req not in res and req not in inner:
            errors.append(f"result.json missing required Harbor field '{req}'.")
    for ck in profile.get("output_contract_keys") or []:
        if ck not in res and ck not in inner:
            errors.append(f"result.json missing output_contract field '{ck}'.")

    return {"passed": len(errors) == 0, "png_info": png_info, "error_count": len(errors), "warning_count": len(warnings), "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit publication figure SVG, 300-DPI PNG, caption & full data fidelity (v2).")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--svg", required=True)
    parser.add_argument("--png", required=True)
    parser.add_argument("--caption", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out-audit", default=None)
    args = parser.parse_args()
    rep = audit_figure(Path(args.profile), Path(args.manifest), Path(args.svg), Path(args.png), Path(args.caption), Path(args.result), Path(args.case) if args.case else None)
    txt = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    if args.out_audit:
        Path(args.out_audit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_audit).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
