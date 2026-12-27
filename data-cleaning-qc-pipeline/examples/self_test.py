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
        ct.write_dropped_duplicates_csv(dropped, out1 / "dropped_duplicates.csv")
        assert (out1 / "dropped_duplicates.csv").is_file() and "S1" in (out1 / "dropped_duplicates.csv").read_text(encoding="utf-8")
        impact = ct.build_before_after_impact_table(rows, cleaned_rows, ["strength (MPa)", "conc (mg/L)"])
        assert len(impact) == 2 and impact[0]["before_rows"] == 5 and impact[0]["after_rows"] == 4
        ct.write_strict_json(out1 / "unit_conversion_map.json", {"conversions": convs})
        log_obj = {"rows_raw": 5, "rows_cleaned": 4, "unit_conversions": convs, "duplicates_dropped": dropped, "before_after_impact": impact}
        ct.write_strict_json(out1 / "cleaning_log.json", log_obj)
        (out1 / "applied_rules.json").write_text('{"primary_keys": ["sample_id"], "zero_imputation": true}\n', encoding="utf-8")
        scaf_path = wk1 / "reproduce_cleaning_scaffold.py"
        scaf_path.write_text(icc.render_scaffold_script(prof, str(SCRIPTS)), encoding="utf-8")
        compile(scaf_path.read_text(encoding="utf-8"), str(scaf_path), "exec")
        (out1 / "reproduce_cleaning.py").write_text(scaf_path.read_text(encoding="utf-8"), encoding="utf-8")
        qc = ct.compute_reconciled_qc_summary(out1 / "cleaned_data.csv", log_obj)
        assert qc["rows_cleaned"] == 4 and qc["below_lod_count"] == 1 and qc["sentinel_count"] == 1 and qc["aggregate_pm_preserved"] == 1

        (out1 / "data_quality_report.md").write_text(f"# Data Quality Report\n- Cleaned rows: {qc['rows_cleaned']}\n- Unit conversions: {qc['unit_conversions_applied']}\n", encoding="utf-8")
        ct.write_strict_json(out1 / "result.json", {"case_id": "clean-v4-01", "status": "success", "qc_summary": qc, "custom_note": "keep"})

        au = aco.audit(wk1 / "cleaning_profile.json", out1 / "cleaned_data.csv", out1, out1 / "data_quality_report.md", out1 / "result.json")
        assert au["passed"] and au["unit_conversions_verified"] == 2, f"Audit failed: {au}"

        # ---- TEST 1b: SQLite read-only fallback ----
        import sqlite3
        in_db = td / "in_db"
        in_db.mkdir()
        conn = sqlite3.connect(str(in_db / "sample.db"))
        conn.execute("CREATE TABLE agg (id TEXT, pressure_mpa REAL)")
        conn.executemany("INSERT INTO agg VALUES (?, ?)", [("A", 10.5), ("B", 20.0), ("A", 10.5)])
        conn.commit()
        conn.close()
        prof_db = icc.inspect_cleaning_case(in_db)
        assert len(prof_db["data_tables"]) == 1 and prof_db["data_tables"][0]["exact_duplicates"] == 1

        # ---- TEST 2: Long-format grouped outlier detection (never pools scales!) ----
        lrows = [{"metric": "pH", "val": v} for v in ("7.0", "7.1", "7.0", "7.2", "7.1")] + \
                [{"metric": "temp_K", "val": v} for v in ("300", "301", "299", "300", "450")]
        outs = ct.grouped_long_outliers(lrows, "metric", "val")
        assert outs.get("pH") == [] and outs.get("temp_K") == [9], f"Grouped outliers failed: {outs}"

        # ---- TEST 3: Negative-exponent SI unit conversion (mg·L⁻¹ -> g/L) ----
        cv, fac, st = ct.convert_unit_decimal("500", "mg·L⁻¹", "g/L")
        assert st == "converted" and str(cv.normalize()) == "0.5"

        # ---- TEST 4: Negative guards — non-reversible unit map & row-accounting mismatch ----
        ct.write_strict_json(out1 / "unit_conversion_map.json", {"conversions": [{"before_value": "100", "factor": "0.001", "after_value": "99"}]})
        au_bad = aco.audit(wk1 / "cleaning_profile.json", out1 / "cleaned_data.csv", out1, out1 / "data_quality_report.md", out1 / "result.json")
        assert not au_bad["passed"] and any("mismatch" in e.lower() for e in au_bad["errors"])
        ct.write_strict_json(out1 / "unit_conversion_map.json", {"conversions": convs})
        ct.write_strict_json(out1 / "cleaning_log.json", {"rows_raw": 10, "rows_cleaned": 9, "duplicates_dropped": dropped})
        au_bad2 = aco.audit(wk1 / "cleaning_profile.json", out1 / "cleaned_data.csv", out1, out1 / "data_quality_report.md", out1 / "result.json")
        assert not au_bad2["passed"] and any("row accounting" in e.lower() for e in au_bad2["errors"])

    print("PASS: data-cleaning-qc-pipeline v5 self_test (fault scan + scaffold + SQLite + Decimal SI + mean±SD + dropped_dups + impact table + row-accounting audit)!")


if __name__ == "__main__":
    run_tests()
