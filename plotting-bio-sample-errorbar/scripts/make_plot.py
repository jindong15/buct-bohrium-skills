#!/usr/bin/env python3
"""
make_plot.py — Biological technical-replicate aggregator, paired-design filter,
linear/log10 summary & error-bar plotter, and English caption generator
for challenge-c4f793cd.

Usage:
    python3 make_plot.py <raw.csv> <design.json> <output_dir>
"""

from __future__ import annotations

import csv
import html
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b"]

# Approximate two-sided t_{0.975, df} for 95% CI when df = n - 1
T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 12: 2.179, 15: 2.131, 20: 2.086, 30: 2.042,
}


def _t_crit(df: int) -> float:
    if df <= 0:
        return 1.96
    if df in T_CRIT_95:
        return T_CRIT_95[df]
    keys = sorted(T_CRIT_95)
    for k in keys:
        if df <= k:
            return T_CRIT_95[k]
    return 1.96


def _pick_col(headers: List[str], explicit: Optional[str], candidates: Tuple[str, ...]) -> Optional[str]:
    if explicit and explicit in headers:
        return explicit
    low_map = {h.lower().strip(): h for h in headers}
    if explicit and explicit.lower().strip() in low_map:
        return low_map[explicit.lower().strip()]
    for c in candidates:
        if c in low_map:
            return low_map[c]
    return None


def _compute_stats(vals: List[float], scale: str, err_type: str) -> Dict[str, Any]:
    is_log = "log" in scale.lower()
    work_vals = [math.log10(v) for v in vals if v > 0] if is_log else list(vals)
    n = len(work_vals)
    if n == 0:
        return {"n": 0, "center": 0.0, "low": 0.0, "high": 0.0}
    mu = statistics.mean(work_vals)
    sd = statistics.stdev(work_vals) if n >= 2 else 0.0
    sem = sd / math.sqrt(n) if n >= 1 else 0.0

    et = err_type.lower().strip()
    if "sem" in et or "se" == et:
        delta = sem
        err_label = "SEM"
    elif "ci" in et or "95" in et:
        delta = _t_crit(n - 1) * sem
        err_label = "95% CI"
    elif "iqr" in et:
        s_vals = sorted(work_vals)
        q1 = s_vals[max(0, n // 4)]
        q3 = s_vals[min(n - 1, (3 * n) // 4)]
        med = statistics.median(s_vals)
        if is_log:
            return {"n": n, "center": 10 ** med, "low": 10 ** q1, "high": 10 ** q3, "err_label": "IQR", "center_label": "geometric median"}
        return {"n": n, "center": med, "low": q1, "high": q3, "err_label": "IQR", "center_label": "median"}
    else:
        delta = sd
        err_label = "SD"

    if is_log:
        return {
            "n": n,
            "center": 10 ** mu,
            "low": 10 ** (mu - delta),
            "high": 10 ** (mu + delta),
            "err_label": err_label,
            "center_label": "geometric mean",
        }
    return {
        "n": n,
        "center": mu,
        "low": mu - delta,
        "high": mu + delta,
        "err_label": err_label,
        "center_label": "mean",
    }


def _render_svg_and_png(
    out_svg: Path,
    out_png: Path,
    groups: List[str],
    indiv_by_group: Dict[str, Dict[str, float]],
    stats_by_group: Dict[str, Dict[str, Any]],
    paired: bool,
    paired_ids: List[str],
    scale: str,
    y_label: str,
    title: str,
) -> None:
    is_log = "log" in scale.lower()
    all_vals: List[float] = []
    for g in groups:
        all_vals.extend(indiv_by_group[g].values())
        st = stats_by_group[g]
        if st["n"] > 0:
            all_vals.extend([st["low"], st["high"], st["center"]])
    all_vals = [v for v in all_vals if not (is_log and v <= 0)] or [1.0, 10.0]

    if is_log:
        lo_v = 10 ** math.floor(math.log10(min(all_vals)) - 0.15)
        hi_v = 10 ** math.ceil(math.log10(max(all_vals)) + 0.15)
    else:
        ymin_raw, ymax_raw = min(all_vals), max(all_vals)
        pad = max(1e-6, (ymax_raw - ymin_raw) * 0.15)
        lo_v = min(0.0, ymin_raw - pad) if ymin_raw >= 0 else ymin_raw - pad
        hi_v = ymax_raw + pad

    W, H = 760, 520
    mx0, my0, mx1, my1 = 95, 55, 710, 440
    pw, ph = mx1 - mx0, my1 - my0

    def map_y(yv: float) -> float:
        if is_log:
            lo_l, hi_l = math.log10(lo_v), math.log10(hi_v)
            frac = (math.log10(max(yv, lo_v)) - lo_l) / max(1e-12, hi_l - lo_l)
        else:
            frac = (yv - lo_v) / max(1e-12, hi_v - lo_v)
        return my1 - max(0.0, min(1.0, frac)) * ph

    gx = {g: mx0 + (i + 0.5) * pw / max(1, len(groups)) for i, g in enumerate(groups)}

    elems: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
    ]
    if title:
        elems.append(f'  <text x="{(mx0 + mx1) / 2:.1f}" y="30" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#111111">{html.escape(title)}</text>')

    for k in range(6):
        frac = k / 5.0
        ty = my1 - frac * ph
        yv = (10 ** (math.log10(lo_v) + frac * (math.log10(hi_v) - math.log10(lo_v)))) if is_log else (lo_v + frac * (hi_v - lo_v))
        elems.append(f'  <line x1="{mx0}" y1="{ty:.1f}" x2="{mx1}" y2="{ty:.1f}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <line x1="{mx0 - 5}" y1="{ty:.1f}" x2="{mx0}" y2="{ty:.1f}" stroke="#222222" stroke-width="1.2"/>')
        elems.append(f'  <text x="{mx0 - 10}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="11" fill="#333333">{yv:.3g}</text>')

    elems.append(f'  <line x1="{mx0}" y1="{my0}" x2="{mx0}" y2="{my1}" stroke="#222222" stroke-width="1.5"/>')
    elems.append(f'  <line x1="{mx0}" y1="{my1}" x2="{mx1}" y2="{my1}" stroke="#222222" stroke-width="1.5"/>')
    elems.append(f'  <text x="24" y="{(my0 + my1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#111111" transform="rotate(-90 24 {(my0 + my1) / 2:.1f})">{html.escape(y_label)}</text>')

    # Paired connecting lines
    if paired and len(groups) >= 2:
        for sid in paired_ids:
            pts = [(gx[g], map_y(indiv_by_group[g][sid])) for g in groups if sid in indiv_by_group[g]]
            if len(pts) >= 2:
                p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
                elems.append(f'  <polyline fill="none" stroke="#bbbbbb" stroke-width="1.2" points="{p_str}"/>')

    # Points + summary center + error bars
    for gi, g in enumerate(groups):
        col = PALETTE[gi % len(PALETTE)]
        cx = gx[g]
        elems.append(f'  <text x="{cx:.1f}" y="{my1 + 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111111">{html.escape(g)} (n={stats_by_group[g]["n"]})</text>')
        pts_list = list(indiv_by_group[g].items())
        for pi, (_, val) in enumerate(pts_list):
            jitter = 0.0 if paired else ((pi - (len(pts_list) - 1) / 2.0) * 6.0)
            px_pt = cx + max(-22.0, min(22.0, jitter))
            py_pt = map_y(val)
            elems.append(f'  <circle cx="{px_pt:.1f}" cy="{py_pt:.1f}" r="4.2" fill="{col}" fill-opacity="0.78" stroke="#ffffff" stroke-width="0.8"/>')

        st = stats_by_group[g]
        if st["n"] > 0:
            y_c, y_lo, y_hi = map_y(st["center"]), map_y(st["low"]), map_y(st["high"])
            elems.append(f'  <line x1="{cx:.1f}" y1="{y_hi:.1f}" x2="{cx:.1f}" y2="{y_lo:.1f}" stroke="#111111" stroke-width="2.0"/>')
            elems.append(f'  <line x1="{cx - 10:.1f}" y1="{y_hi:.1f}" x2="{cx + 10:.1f}" y2="{y_hi:.1f}" stroke="#111111" stroke-width="2.0"/>')
            elems.append(f'  <line x1="{cx - 10:.1f}" y1="{y_lo:.1f}" x2="{cx + 10:.1f}" y2="{y_lo:.1f}" stroke="#111111" stroke-width="2.0"/>')
            elems.append(f'  <line x1="{cx - 16:.1f}" y1="{y_c:.1f}" x2="{cx + 16:.1f}" y2="{y_c:.1f}" stroke="#111111" stroke-width="2.6"/>')

    elems.append("</svg>")
    out_svg.write_text("\n".join(elems) + "\n", encoding="utf-8")

    # Render 600 dpi PNG
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(6.2, 4.4), dpi=600)
        if paired and len(groups) >= 2:
            for sid in paired_ids:
                xs = [i for i, g in enumerate(groups) if sid in indiv_by_group[g]]
                ys = [indiv_by_group[g][sid] for g in groups if sid in indiv_by_group[g]]
                if len(xs) >= 2:
                    ax.plot(xs, ys, color="#bbbbbb", lw=1.0, zorder=1)
        for i, g in enumerate(groups):
            col = PALETTE[i % len(PALETTE)]
            vals = list(indiv_by_group[g].values())
            ax.scatter([i] * len(vals), vals, color=col, alpha=0.8, s=36, zorder=3)
            st = stats_by_group[g]
            if st["n"] > 0:
                ax.errorbar([i], [st["center"]], yerr=[[st["center"] - st["low"]], [st["high"] - st["center"]]],
                            fmt="_", color="#111111", elinewidth=1.8, capsize=6, markersize=14, zorder=4)
        if is_log:
            ax.set_yscale("log")
        ax.set_xticks(range(len(groups)))
        ax.set_xticklabels([f"{g}\n(n={stats_by_group[g]['n']})" for g in groups])
        ax.set_ylabel(y_label)
        if title:
            ax.set_title(title)
        fig.tight_layout()
        fig.savefig(str(out_png), dpi=600)
        plt.close(fig)
    except ImportError:
        from PIL import Image, ImageDraw
        scale_f = 3
        im = Image.new("RGB", (W * scale_f, H * scale_f), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.rectangle([mx0 * scale_f, my0 * scale_f, mx1 * scale_f, my1 * scale_f], outline=(30, 30, 30), width=3)
        if paired and len(groups) >= 2:
            for sid in paired_ids:
                pts = [(int(gx[g] * scale_f), int(map_y(indiv_by_group[g][sid]) * scale_f)) for g in groups if sid in indiv_by_group[g]]
                if len(pts) >= 2:
                    d.line(pts, fill=(180, 180, 180), width=2)
        for gi, g in enumerate(groups):
            cx = int(gx[g] * scale_f)
            for val in indiv_by_group[g].values():
                py = int(map_y(val) * scale_f)
                d.ellipse([cx - 10, py - 10, cx + 10, py + 10], fill=(31, 119, 180))
            st = stats_by_group[g]
            if st["n"] > 0:
                yc, ylo, yhi = int(map_y(st["center"]) * scale_f), int(map_y(st["low"]) * scale_f), int(map_y(st["high"]) * scale_f)
                d.line([(cx, yhi), (cx, ylo)], fill=(17, 17, 17), width=4)
                d.line([(cx - 30, yc), (cx + 30, yc)], fill=(17, 17, 17), width=6)
        im.save(str(out_png), format="PNG", dpi=(600, 600))


def run_bio_plot(raw_csv: Path, design_json: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    design = json.loads(design_json.read_text(encoding="utf-8", errors="replace"))
    with raw_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = list(reader.fieldnames or [])
        rows = list(reader)

    col_group = _pick_col(headers, design.get("group_col") or design.get("group_column"), ("group", "condition", "treatment", "cohort"))
    col_subj = _pick_col(headers, design.get("subject_col") or design.get("sample_col") or design.get("individual_col"), ("subject_id", "sample_id", "individual_id", "biological_replicate", "subject", "sample", "id"))
    col_val = _pick_col(headers, design.get("value_col") or design.get("y_col"), ("value", "measurement", "y", "signal", "concentration", "titer", "reading"))

    if not (col_group and col_subj and col_val):
        raise ValueError(f"Missing required columns in {headers} (group={col_group}, subject={col_subj}, value={col_val})")

    scale = str(design.get("scale") or design.get("processing_scale") or ("log10" if design.get("log_scale") else "linear"))
    err_type = str(design.get("error_bar") or design.get("error_type") or "SD")
    paired = bool(design.get("paired", False))
    y_label = str(design.get("y_label") or col_val)
    title = str(design.get("title") or "")
    is_log = "log" in scale.lower()

    # 1. Collect technical replicates per (group, subject)
    raw_buckets: Dict[str, Dict[str, List[float]]] = {}
    group_order: List[str] = list(design.get("groups") or [])
    for r in rows:
        g = str(r.get(col_group) or "").strip()
        s = str(r.get(col_subj) or "").strip()
        v_str = str(r.get(col_val) or "").strip()
        if not g or not s or not v_str:
            continue
        try:
            v = float(v_str)
        except ValueError:
            continue
        if is_log and v <= 0:
            continue
        if g not in group_order:
            group_order.append(g)
        raw_buckets.setdefault(g, {}).setdefault(s, []).append(math.log10(v) if is_log else v)

    # 2. Aggregate technical replicates to individual level
    indiv_by_group: Dict[str, Dict[str, float]] = {}
    for g in group_order:
        indiv_by_group[g] = {}
        for s, vals in raw_buckets.get(g, {}).items():
            agg = statistics.mean(vals)
            indiv_by_group[g][s] = (10 ** agg) if is_log else agg

    # 3. Paired completeness filter
    excluded_subjects: List[str] = []
    paired_ids: List[str] = []
    if paired and len(group_order) >= 2:
        all_subjs = sorted({s for g in group_order for s in indiv_by_group.get(g, {})})
        for s in all_subjs:
            if all(s in indiv_by_group.get(g, {}) for g in group_order):
                paired_ids.append(s)
            else:
                excluded_subjects.append(s)
                for g in group_order:
                    indiv_by_group[g].pop(s, None)

    stats_by_group = {g: _compute_stats(list(indiv_by_group[g].values()), scale, err_type) for g in group_order}

    svg_path = out_dir / "figure.svg"
    png_path = out_dir / "figure.png"
    _render_svg_and_png(svg_path, png_path, group_order, indiv_by_group, stats_by_group, paired, paired_ids, scale, y_label, title)

    # 4. Consistent English caption
    st0 = stats_by_group[group_order[0]] if group_order else {"center_label": "mean", "err_label": err_type, "n": 0}
    n_desc = ", ".join(f"{g} (n = {stats_by_group[g]['n']})" for g in group_order)
    scale_desc = "log10-transformed scale (displayed in original units)" if is_log else "linear scale"
    pair_desc = f"Paired biological individuals ({len(paired_ids)} complete pairs connected by gray lines; {len(excluded_subjects)} incomplete individual(s) excluded). " if paired else ""
    caption = (
        f"Individual biological replicate values and group summaries for {y_label}. "
        f"Technical replicates were averaged per biological individual prior to group summarization on a {scale_desc}. "
        f"{pair_desc}"
        f"Horizontal bars and error bars represent the {st0.get('center_label', 'mean')} and {st0.get('err_label', err_type)} across independent samples: {n_desc}."
    )
    (out_dir / "caption.txt").write_text(caption + "\n", encoding="utf-8")

    res = {
        "case_id": design.get("case_id") or "",
        "result": {
            "svg_file": "figure.svg",
            "png_file": "figure.png",
            "caption_file": "caption.txt",
            "groups": {g: {"n": stats_by_group[g]["n"], "center": round(stats_by_group[g]["center"], 6)} for g in group_order},
            "excluded_incomplete_pairs": excluded_subjects,
        },
        "evidence": [f"Aggregated {len(rows)} raw rows into {sum(stats_by_group[g]['n'] for g in group_order)} biological observations across {group_order}."],
        "status": "success",
        "uncertainties": [],
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: make_plot.py <raw.csv> <design.json> <output_dir>", file=sys.stderr)
        return 2
    res = run_bio_plot(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
