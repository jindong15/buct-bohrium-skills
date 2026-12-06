#!/usr/bin/env python3
"""
plot_cycles.py — Battery charge/discharge voltage-profile and cycle-performance
vector SVG plotter for challenge-c855eb23.

Pure Python 3.8+ stdlib.
Usage:
    python3 plot_cycles.py <data.csv> <requirements.json> <output_dir>
"""

from __future__ import annotations

import csv
import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#17becf"]


def _pick_col(headers: List[str], explicit: Optional[str], candidates: Tuple[str, ...]) -> Optional[str]:
    if explicit and explicit in headers:
        return explicit
    low_map = {h.lower().strip(): h for h in headers}
    if explicit and explicit.lower().strip() in low_map:
        return low_map[explicit.lower().strip()]
    for c in candidates:
        if c in low_map:
            return low_map[c]
    for h in headers:
        hl = h.lower()
        if any(c in hl for c in candidates):
            return h
    return None


def _mass_in_grams(req: Dict[str, Any]) -> Optional[float]:
    if req.get("active_mass_g") is not None:
        return float(req["active_mass_g"])
    if req.get("active_mass_mg") is not None:
        return float(req["active_mass_mg"]) / 1000.0
    m = req.get("active_mass") or req.get("mass")
    if m is not None:
        unit = str(req.get("mass_unit") or req.get("active_mass_unit") or "mg").lower().strip()
        val = float(m)
        return val if unit == "g" else val / 1000.0
    return None


def _classify_step(step_val: str, current_val: Optional[float]) -> str:
    s = step_val.lower().strip()
    if any(k in s for k in ("dis", "dchg", "放电")):
        return "discharge"
    if any(k in s for k in ("chg", "charge", "充电")):
        return "charge"
    if any(k in s for k in ("rest", "ocv", "静置", "搁置")):
        return "rest"
    if current_val is not None:
        if current_val > 1e-9:
            return "charge"
        if current_val < -1e-9:
            return "discharge"
    return "unknown"


def _to_specific_cap(cap_val: float, cap_unit: str, mass_g: Optional[float]) -> float:
    u = cap_unit.lower().strip()
    if "mah/g" in u or "mah g-1" in u or "specific" in u:
        return cap_val
    if "uah" in u:
        cap_mah = cap_val / 1000.0
    elif u == "ah" or "ah/" not in u and u.startswith("ah"):
        cap_mah = cap_val * 1000.0
    else:
        cap_mah = cap_val
    if mass_g and mass_g > 0:
        return cap_mah / mass_g
    return cap_mah


def _render_svg(
    out_svg: Path,
    curve_cycles: List[int],
    curves_by_cycle: Dict[int, Dict[str, List[Tuple[float, float]]]],
    cycle_summary: List[Dict[str, Any]],
    cap_type: str,
    retention_pct: Optional[float],
    base_cycle: int,
    width_px: int,
) -> None:
    W = max(860, width_px)
    H = 440
    # Panel A (left: V vs Q), Panel B (right: Q & CE vs Cycle)
    p1 = (80, 50, W // 2 - 45, 365)
    p2 = (W // 2 + 65, 50, W - 85, 365)

    elems: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
    ]

    # --- Panel A: Charge/Discharge Profiles ---
    ax0, ay0, ax1, ay1 = p1
    apw, aph = ax1 - ax0, ay1 - ay0
    all_q = [q for cyc in curve_cycles for ph in ("charge", "discharge") for q, _ in curves_by_cycle.get(cyc, {}).get(ph, [])]
    all_v = [v for cyc in curve_cycles for ph in ("charge", "discharge") for _, v in curves_by_cycle.get(cyc, {}).get(ph, [])]
    q_min, q_max = 0.0, max(all_q) * 1.08 if all_q else 200.0
    v_min = max(0.0, min(all_v) - 0.2) if all_v else 2.5
    v_max = max(all_v) + 0.2 if all_v else 4.5

    def mx_a(q: float) -> float:
        return ax0 + (q - q_min) / max(1e-9, q_max - q_min) * apw

    def my_a(v: float) -> float:
        return ay1 - (v - v_min) / max(1e-9, v_max - v_min) * aph

    elems.append(f'  <text x="{(ax0 + ax1) / 2:.1f}" y="28" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#111111">(a) Charge/Discharge Profiles</text>')
    for k in range(5):
        f = k / 4.0
        tx, ty = ax0 + f * apw, ay1 - f * aph
        qv, vv = q_min + f * (q_max - q_min), v_min + f * (v_max - v_min)
        elems.append(f'  <line x1="{tx:.1f}" y1="{ay0}" x2="{tx:.1f}" y2="{ay1}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <text x="{tx:.1f}" y="{ay1 + 18}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#333333">{qv:.0f}</text>')
        elems.append(f'  <line x1="{ax0}" y1="{ty:.1f}" x2="{ax1}" y2="{ty:.1f}" stroke="#eeeeee" stroke-width="1"/>')
        elems.append(f'  <text x="{ax0 - 8}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="10" fill="#333333">{vv:.2f}</text>')
    elems.append(f'  <rect x="{ax0}" y="{ay0}" width="{apw}" height="{aph}" fill="none" stroke="#222222" stroke-width="1.3"/>')
    elems.append(f'  <text x="{(ax0 + ax1) / 2:.1f}" y="{H - 20}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111111">Specific Capacity (mAh/g)</text>')
    elems.append(f'  <text x="22" y="{(ay0 + ay1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111111" transform="rotate(-90 22 {(ay0 + ay1) / 2:.1f})">Voltage (V)</text>')

    for idx, cyc in enumerate(curve_cycles):
        col = PALETTE[idx % len(PALETTE)]
        for ph in ("charge", "discharge"):
            pts = curves_by_cycle.get(cyc, {}).get(ph, [])
            if pts:
                p_str = " ".join(f"{mx_a(q):.1f},{my_a(v):.1f}" for q, v in pts)
                dash = ' stroke-dasharray="4,3"' if ph == "charge" else ""
                elems.append(f'  <polyline fill="none" stroke="{col}" stroke-width="1.8"{dash} points="{p_str}"/>')
        ly = ay0 + 16 + idx * 18
        elems.append(f'  <line x1="{ax1 - 95}" y1="{ly}" x2="{ax1 - 75}" y2="{ly}" stroke="{col}" stroke-width="2"/>')
        elems.append(f'  <text x="{ax1 - 70}" y="{ly + 4}" font-family="Arial, sans-serif" font-size="10" fill="#111111">Cycle {cyc}</text>')

    # --- Panel B: Cycle Capacity & Coulombic Efficiency ---
    bx0, by0, bx1, by1 = p2
    bpw, bph = bx1 - bx0, by1 - by0
    cycs = [r["cycle"] for r in cycle_summary]
    caps = [r[cap_type] for r in cycle_summary if r.get(cap_type) is not None]
    c_min = min(cycs) if cycs else 1
    c_max = max(cycs) if cycs and max(cycs) > min(cycs) else c_min + 1
    cap_top = max(caps) * 1.15 if caps else 200.0

    def mx_b(c: int) -> float:
        return bx0 + (c - c_min) / max(1e-9, c_max - c_min) * bpw

    def my_cap(q: float) -> float:
        return by1 - max(0.0, min(1.0, q / max(1e-9, cap_top))) * bph

    def my_ce(ce: float) -> float:
        return by1 - max(0.0, min(1.0, ce / 110.0)) * bph

    elems.append(f'  <text x="{(bx0 + bx1) / 2:.1f}" y="28" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#111111">(b) Cycling Stability &amp; CE</text>')
    for k in range(5):
        f = k / 4.0
        tx, ty = bx0 + f * bpw, by1 - f * bph
        cv, qv, cev = c_min + f * (c_max - c_min), f * cap_top, f * 110.0
        elems.append(f'  <text x="{tx:.1f}" y="{by1 + 18}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#333333">{cv:.0f}</text>')
        elems.append(f'  <text x="{bx0 - 8}" y="{ty + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="10" fill="#1f77b4">{qv:.0f}</text>')
        elems.append(f'  <text x="{bx1 + 8}" y="{ty + 4:.1f}" text-anchor="start" font-family="Arial, sans-serif" font-size="10" fill="#d62728">{cev:.0f}%</text>')
    elems.append(f'  <rect x="{bx0}" y="{by0}" width="{bpw}" height="{bph}" fill="none" stroke="#222222" stroke-width="1.3"/>')
    elems.append(f'  <text x="{(bx0 + bx1) / 2:.1f}" y="{H - 20}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111111">Cycle Number</text>')
    elems.append(f'  <text x="{bx0 - 44}" y="{(by0 + by1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#1f77b4" transform="rotate(-90 {bx0 - 44} {(by0 + by1) / 2:.1f})">{html.escape(cap_type.title())} Capacity (mAh/g)</text>')
    elems.append(f'  <text x="{bx1 + 48}" y="{(by0 + by1) / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#d62728" transform="rotate(-90 {bx1 + 48} {(by0 + by1) / 2:.1f})">Coulombic Efficiency (%)</text>')

    cap_pts = [(mx_b(r["cycle"]), my_cap(r[cap_type])) for r in cycle_summary if r.get(cap_type) is not None]
    ce_pts = [(mx_b(r["cycle"]), my_ce(r["ce_pct"])) for r in cycle_summary if r.get("ce_pct") is not None]
    if cap_pts:
        elems.append(f'  <polyline fill="none" stroke="#1f77b4" stroke-width="2.0" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in cap_pts) + '"/>')
        for x, y in cap_pts:
            elems.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#1f77b4"/>')
    if ce_pts:
        elems.append(f'  <polyline fill="none" stroke="#d62728" stroke-width="1.6" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in ce_pts) + '"/>')
    if retention_pct is not None:
        elems.append(f'  <text x="{bx0 + 10}" y="{by1 - 12}" font-family="Arial, sans-serif" font-size="11" fill="#111111">Retention (vs Cycle {base_cycle}): {retention_pct:.1f}%</text>')

    elems.append("</svg>")
    out_svg.write_text("\n".join(elems) + "\n", encoding="utf-8")


def run_battery_plot(csv_path: Path, req_path: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    req = json.loads(req_path.read_text(encoding="utf-8", errors="replace"))
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = list(reader.fieldnames or [])
        rows = list(reader)

    col_cyc = _pick_col(headers, req.get("cycle_col"), ("cycle", "cycle_index", "cyc"))
    col_step = _pick_col(headers, req.get("step_col"), ("step_type", "step", "state", "mode", "phase"))
    col_volt = _pick_col(headers, req.get("voltage_col"), ("voltage", "ewe", "potential", "volt"))
    col_cap = _pick_col(headers, req.get("capacity_col"), ("specific_capacity", "capacity", "cap"))
    col_cur = _pick_col(headers, req.get("current_col"), ("current", "i_ma"))

    mass_g = _mass_in_grams(req)
    cap_unit = str(req.get("capacity_unit") or ("mAh/g" if (col_cap and "specific" in col_cap.lower()) else "mAh"))
    cap_type = str(req.get("capacity_type") or "discharge").lower().strip()
    if cap_type not in ("charge", "discharge"):
        cap_type = "discharge"
    ce_def = str(req.get("ce_definition") or "discharge/charge").lower().strip()
    base_cycle = int(req.get("retention_base_cycle") or 1)
    target_cycles = [int(x) for x in (req.get("target_cycles") or [])]
    width_px = int(req.get("figure_width_px") or 920)

    curves: Dict[int, Dict[str, List[Tuple[float, float]]]] = {}
    for r in rows:
        try:
            cyc = int(float(str(r.get(col_cyc) or "").strip()))
            v_val = float(str(r.get(col_volt) or "").strip())
            q_raw = float(str(r.get(col_cap) or "").strip())
        except (ValueError, TypeError):
            continue
        cur_val = None
        if col_cur and str(r.get(col_cur) or "").strip():
            try:
                cur_val = float(str(r[col_cur]).strip())
            except ValueError:
                pass
        phase = _classify_step(str(r.get(col_step) or "") if col_step else "", cur_val)
        if phase not in ("charge", "discharge"):
            continue
        q_spec = _to_specific_cap(q_raw, cap_unit, mass_g)
        curves.setdefault(cyc, {}).setdefault(phase, []).append((q_spec, v_val))

    all_cycles = sorted(curves.keys())
    if not target_cycles:
        target_cycles = all_cycles[:5] if len(all_cycles) <= 5 else [all_cycles[0], all_cycles[len(all_cycles) // 2], all_cycles[-1]]

    missing_cycles = [c for c in target_cycles if c not in curves]
    valid_curve_cycles = [c for c in target_cycles if c in curves]

    cycle_summary: List[Dict[str, Any]] = []
    for cyc in all_cycles:
        q_chg = max((q for q, _ in curves[cyc].get("charge", [])), default=None)
        q_dis = max((q for q, _ in curves[cyc].get("discharge", [])), default=None)
        ce_pct = None
        if q_chg and q_dis and q_chg > 0 and q_dis > 0:
            ce_pct = (q_chg / q_dis * 100.0) if "charge/discharge" in ce_def and not ce_def.startswith("discharge") else (q_dis / q_chg * 100.0)
        cycle_summary.append({"cycle": cyc, "charge": q_chg, "discharge": q_dis, "ce_pct": ce_pct})

    # Compute capacity retention vs base_cycle
    base_entry = next((r for r in cycle_summary if r["cycle"] == base_cycle and r.get(cap_type)), None)
    last_entry = next((r for r in reversed(cycle_summary) if r.get(cap_type)), None)
    retention_pct = None
    if base_entry and last_entry and base_entry[cap_type] > 0:
        retention_pct = round(last_entry[cap_type] / base_entry[cap_type] * 100.0, 2)

    svg_path = out_dir / "figure.svg"
    _render_svg(svg_path, valid_curve_cycles, curves, cycle_summary, cap_type, retention_pct, base_cycle, width_px)

    uncertainties = [f"Missing target cycle(s) in CSV (not interpolated): {missing_cycles}"] if missing_cycles else []
    res = {
        "case_id": req.get("case_id") or "",
        "result": {
            "svg_file": "figure.svg",
            "active_mass_g": mass_g,
            "capacity_type": cap_type,
            "retention_base_cycle": base_cycle,
            "capacity_retention_pct": retention_pct,
            "valid_cycles": all_cycles,
            "plotted_curve_cycles": valid_curve_cycles,
        },
        "evidence": [f"Processed {len(rows)} rows across {len(all_cycles)} valid cycles from {csv_path.name}; capacity_retention={retention_pct}%."],
        "status": "success" if all_cycles else "failed",
        "uncertainties": uncertainties,
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: plot_cycles.py <data.csv> <requirements.json> <output_dir>", file=sys.stderr)
        return 2
    res = run_battery_plot(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
