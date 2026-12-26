#!/usr/bin/env python3
"""Offline self-test for data-cleaning-qc-pipeline v4 (workorder Co-Pilot toolkit)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inspect_cleaning_case as icc  # noqa: E402
import cleaning_toolkit as ct  # noqa: E402
import audit_cleaning_output as aco  # noqa: E402


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)

        # ---- TEST 1: Published aggregate table with BOM, preamble, mojibake, inline units, mean±SD, LOD, sentinel, dup ----
        in1, wk1, out1 = td / "in1", td / "wk1", td / "out1"
        in1.mkdir(); wk1.mkdir(); out1.mkdir()
        raw_csv = (
            "\ufeff# Transcribed aggregate table\n"
            "sample_id;strength (MPa);conc (mg/L);notes\n"
            "S1;25300 kPa;500 Âµg/mL;ok\n"
            "S2;12.4 ± 0.8;0;true zero\n"
            "S3;<LOD;-999;missing sentinel\n"
            "S4;100L;NA;unit guard\n"
            "S1;25300 kPa;500 Âµg/mL;ok\n"
        )
        (in1 / "agg_table.csv").write_bytes(raw_csv.encode("utf-8"))
        (in1 / "dictionary.csv").write_text("field_name,target_unit,min_val,max_val\nstrength,MPa,0,100\nconc,mg/L,0,1000\n", encoding="utf-8")
        (in1 / "case.json").write_text(json.dumps({
            "case_id": "clean-v4-01",
            "workorder": {"primary_keys": ["sample_id"], "zero_imputation": True},
            "output_contract": {"required_fields": ["qc_summary"]},
        }, ensure_ascii=False), encoding="utf-8")

        prof = icc.inspect_cleaning_case(in1)
        assert len(prof["data_tables"]) == 1 and len(prof["reference_tables"]) == 1
        assert prof["data_tables"][0]["meta"]["has_bom"] is True
        assert prof["data_tables"][0]["meta"]["preamble_lines"] == 1
        ct.write_strict_json(wk1 / "cleaning_profile.json", prof)

        cols, rows, meta = ct.read_delimited_with_preamble(in1 / "agg_table.csv")
        assert meta["delimiter"] == ";" and len(rows) == 5
        kept, dropped = ct.deduplicate_rows(rows, ["sample_id"])
        assert len(kept) == 4 and len(dropped) == 1

        convs = []
        cleaned_rows = []
        for r in kept:
            s_res = ct.classify_and_clean_cell(r["strength (MPa)"], target_unit="MPa", qc_bounds=(0, 100))
            c_res = ct.classify_and_clean_cell(r["conc (mg/L)"], target_unit="mg/L", qc_bounds=(0, 1000))
            if s_res["conversion"]:
                convs.append(s_res["conversion"])
            if c_res["conversion"]:
                convs.append(c_res["conversion"])
            flags = [x for x in (s_res["flag"], c_res["flag"]) if x != "OK"]
            cleaned_rows.append({
                "sample_id": r["sample_id"],
                "strength (MPa)": s_res["clean"],
                "conc (mg/L)": c_res["clean"],
                "notes": r["notes"],
                "_qc_flags": ";".join(flags) if flags else "OK",
            })

        # Verify exact kPa->MPa & µg/mL->mg/L conversions, preserved mean±SD, true 0, <LOD, sentinel, 100L guard
        assert cleaned_rows[0]["strength (MPa)"] == "25.3", cleaned_rows[0]
        assert cleaned_rows[0]["conc (mg/L)"] == "500", cleaned_rows[0]
        assert "12.4 ± 0.8" in cleaned_rows[1]["strength (MPa)"]
        assert cleaned_rows[1]["conc (mg/L)"] == "0"
        assert cleaned_rows[2]["strength (MPa)"] == "" and "BELOW_LOD" in cleaned_rows[2]["_qc_flags"]
        assert cleaned_rows[2]["conc (mg/L)"] == "" and "SENTINEL" in cleaned_rows[2]["_qc_flags"]
        assert cleaned_rows[3]["strength (MPa)"] == "100L"  # single-letter SI unit NOT stripped!

        ct.save_clean_csv(out1 / "cleaned_data.csv", cleaned_rows, ["sample_id", "strength (MPa)", "conc (mg/L)", "notes", "_qc_flags"])
        ct.write_strict_json(out1 / "unit_conversion_map.json", {"conversions": convs})
        log_obj = {"unit_conversions": convs, "duplicates_dropped": dropped}
        qc = ct.compute_reconciled_qc_summary(out1 / "cleaned_data.csv", log_obj)
        assert qc["rows_cleaned"] == 4 and qc["below_lod_count"] == 1 and qc["sentinel_count"] == 1 and qc["aggregate_pm_preserved"] == 1

        (out1 / "data_quality_report.md").write_text(f"# Data Quality Report\n- Cleaned rows: {qc['rows_cleaned']}\n- Unit conversions: {qc['unit_conversions_applied']}\n", encoding="utf-8")
        ct.write_strict_json(out1 / "result.json", {"case_id": "clean-v4-01", "status": "success", "qc_summary": qc, "custom_note": "keep"})

        au = aco.audit(wk1 / "cleaning_profile.json", out1 / "cleaned_data.csv", out1, out1 / "data_quality_report.md", out1 / "result.json")
        assert au["passed"] and au["unit_conversions_verified"] == 2, f"Audit failed: {au}"

        # ---- TEST 2: Long-format grouped outlier detection (never pools scales!) ----
        lrows = [{"metric": "pH", "val": v} for v in ("7.0", "7.1", "7.0", "7.2", "7.1")] + \
                [{"metric": "temp_K", "val": v} for v in ("300", "301", "299", "300", "450")]
        outs = ct.grouped_long_outliers(lrows, "metric", "val")
        assert outs.get("pH") == [] and outs.get("temp_K") == [9], f"Grouped outliers failed: {outs}"

        # ---- TEST 3: Negative-exponent SI unit conversion (mg·L⁻¹ -> g/L) ----
        cv, fac, st = ct.convert_unit_decimal("500", "mg·L⁻¹", "g/L")
        assert st == "converted" and str(cv.normalize()) == "0.5"

        # ---- TEST 4: Negative guard — non-reversible unit map caught ----
        ct.write_strict_json(out1 / "unit_conversion_map.json", {"conversions": [{"before_value": "100", "factor": "0.001", "after_value": "99"}]})
        au_bad = aco.audit(wk1 / "cleaning_profile.json", out1 / "cleaned_data.csv", out1, out1 / "data_quality_report.md", out1 / "result.json")
        assert not au_bad["passed"] and any("mismatch" in e.lower() for e in au_bad["errors"])

    print("PASS: data-cleaning-qc-pipeline v4 self_test (BOM/preamble/mojibake, Decimal SI + neg-exp + 100L guard, mean±SD preserved, zero imputation, grouped outliers, reversibility audit)!")


if __name__ == "__main__":
    run_tests()
