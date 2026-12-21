#!/usr/bin/env python3
"""Zero-dependency v2 positive & negative self-test for data-cleaning-qc-pipeline."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def _make_sparse_xlsx(path: Path) -> None:
    """Create a minimal valid XLSX with skipped blank cells (A1, B1, C1; row2 has A2 and C2 only)."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>',
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>',
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Samples" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData>'
            '<row r="1">'
            '<c r="A1" t="inlineStr"><is><t>sample_id</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>conc</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>ph</t></is></c>'
            '</row>'
            '<row r="2">'
            '<c r="A2" t="inlineStr"><is><t>X-1</t></is></c>'
            '<c r="C2"><v>7.4</v></c>'
            '</row>'
            '<row r="3">'
            '<c r="A3" t="inlineStr"><is><t>X-2</t></is></c>'
            '<c r="B3"><v>25</v></c>'
            '<c r="C3"><v>6.9</v></c>'
            '</row>'
            '</sheetData></worksheet>',
        )


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        # ===== Positive Case A: Wide-format dirty CSV + distractor dictionary + preamble + mojibake + dates + mean±SD =====
        in_a, work_a, out_a = root / "in_a", root / "work_a", root / "out_a"
        in_a.mkdir(); work_a.mkdir(); out_a.mkdir()

        # Distractor dictionary file (must NOT be chosen as primary data table!)
        (in_a / "data_dictionary.csv").write_text(
            "column_name,unit,description,allowed_min,allowed_max\n"
            "conc,mg/L,Concentration,0,10000\n"
            "ph,unitless,Acidity,0,14\n",
            encoding="utf-8",
        )
        (in_a / "case.json").write_text(json.dumps({
            "case_id": "self-test-clean-v2-wide",
            "primary_keys": ["sample_id"],
            "workorder": {
                "numeric_columns": ["conc", "ph", "yield_agg"],
                "date_columns": ["sample_date"],
                "unit_column": "unit",
                "value_column": "conc",
                "target_unit": "mg/L",
                "qc_bounds": {"ph": {"min": 0.0, "max": 14.0}, "conc": {"min": 0.0, "max": 10000.0}},
                "keep_policy": "most_complete",
            },
            "output_contract": {"required_fields": ["case_id", "cleaned_data_path", "summary_metrics", "duplicate_groups", "unit_conversions", "status", "sources", "uncertainty"]},
        }, ensure_ascii=False), encoding="utf-8")

        dirty_csv = (
            "# Exported from legacy instrument v3\n"
            "sample_id;conc;unit;ph;sample_date;yield_agg\n"
            "S-001;12.5*;Âµg/mL;7.1;2026/3/5;88.2 Â± 1.4\n"
            "S-001;12.5*;Âµg/mL;7.1;2026/3/5;88.2 Â± 1.4\n"
            " s_001 ;12.5;mg/L;7.1;05-Mar-2026;88.2 ± 1.4\n"
            "S-002;500 ug/L;mg/L;6.8;2026.03.06;90.1 ± 0.9\n"
            "S-003;<LOD;mg/L;7.0;46087;NA\n"
            "S-004;-999;mg/L;7.2;20260308;75.0 ± 2.0\n"
            "S-005;0;mg/L;18.5;2026-03-09;80.0 ± 1.1\n"
            "S-006;1.2×10^2;mg/L;7.3;2026-03-10;85.0 ± 1.0\n"
            "S-007;15;mg/L;7.1;2026-03-11;82.0 ± 1.0\n"
        )
        (in_a / "raw_table.csv").write_bytes(b"\xef\xbb\xbf" + dirty_csv.encode("utf-8"))

        run([sys.executable, str(SCRIPTS / "inspect_cleaning_case.py"), "--input-dir", str(in_a), "--out-dir", str(work_a)])
        prof_a = json.loads((work_a / "cleaning_profile.json").read_text(encoding="utf-8"))
        assert prof_a["data_tables"] == ["raw_table.csv"], prof_a
        assert prof_a["reference_tables"] == ["data_dictionary.csv"], prof_a

        run([sys.executable, str(SCRIPTS / "run_cleaning_pipeline.py"), "--profile", str(work_a / "cleaning_profile.json"), "--out-dir", str(out_a)])
        run([
            sys.executable, str(SCRIPTS / "audit_cleaning_output.py"),
            "--profile", str(work_a / "cleaning_profile.json"),
            "--cleaned", str(out_a / "cleaned_data.csv"),
            "--log", str(out_a / "cleaning_log.json"),
            "--report", str(out_a / "data_quality_report.md"),
            "--result", str(out_a / "result.json"),
            "--case", str(in_a / "case.json"),
        ], expect=0)

        with (out_a / "cleaned_data.csv").open("r", encoding="utf-8", newline="") as f:
            rows_a = list(csv.DictReader(f))
        assert len(rows_a) == 7, f"Expected 7 cleaned rows, got {len(rows_a)}"
        by_id = {r["sample_id"].strip().lower().replace("_", "").replace("-", ""): r for r in rows_a}
        assert by_id["s001"]["conc"] == "12.5" and by_id["s001"]["yield_agg"] == "88.2 ± 1.4"
        assert by_id["s001"]["sample_date"] == "2026-03-05"
        assert by_id["s002"]["conc"] == "0.5" and by_id["s002"]["unit"] == "mg/L"
        assert by_id["s003"]["conc"] == "" and "BELOW_LOD" in by_id["s003"]["_qc_flags"]
        assert by_id["s004"]["conc"] == "" and "SENTINEL_MISSING" in by_id["s004"]["_qc_flags"]
        assert by_id["s005"]["conc"] == "0" and by_id["s005"]["ph"] == "" and "QC_OUT_OF_RANGE" in by_id["s005"]["_qc_flags"]
        assert by_id["s006"]["conc"] == "120", by_id["s006"]

        # Verify semantic output_contract mapping (not filename strings!)
        res_a = json.loads((out_a / "result.json").read_text(encoding="utf-8"))
        assert isinstance(res_a["duplicate_groups"], list) and len(res_a["duplicate_groups"]) == 2
        assert isinstance(res_a["unit_conversions"], list) and len(res_a["unit_conversions"]) >= 1

        # ===== Positive Case B: Long-format per-metric + unconvertible mmol/L -> mg/L + sparse XLSX =====
        in_b, work_b, out_b = root / "in_b", root / "work_b", root / "out_b"
        in_b.mkdir(); work_b.mkdir(); out_b.mkdir()
        (in_b / "long_metrics.csv").write_text(
            "rec_id,metric,value,unit\n"
            "R1,temp,300,K\n"
            "R2,conc,500,ng/mL\n"
            "R3,conc,2.5,mmol/L\n",
            encoding="utf-8",
        )
        (in_b / "case.json").write_text(json.dumps({
            "case_id": "self-test-clean-v2-long",
            "primary_keys": ["rec_id"],
            "workorder": {
                "input_file": "long_metrics.csv",
                "metric_column": "metric",
                "value_column": "value",
                "unit_column": "unit",
                "numeric_columns": ["value"],
                "per_metric_rules": {
                    "temp": {"target_unit": "degC", "min": -50, "max": 200},
                    "conc": {"target_unit": "mg/L", "min": 0, "max": 1000},
                },
            },
            "output_contract": {"required_fields": ["case_id", "summary_metrics", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_cleaning_case.py"), "--input-dir", str(in_b), "--out-dir", str(work_b)])
        run([sys.executable, str(SCRIPTS / "run_cleaning_pipeline.py"), "--profile", str(work_b / "cleaning_profile.json"), "--out-dir", str(out_b)])
        run([
            sys.executable, str(SCRIPTS / "audit_cleaning_output.py"),
            "--profile", str(work_b / "cleaning_profile.json"),
            "--cleaned", str(out_b / "cleaned_data.csv"),
            "--log", str(out_b / "cleaning_log.json"),
            "--report", str(out_b / "data_quality_report.md"),
            "--result", str(out_b / "result.json"),
        ], expect=0)
        with (out_b / "cleaned_data.csv").open("r", encoding="utf-8", newline="") as f:
            bmap = {r["rec_id"]: r for r in csv.DictReader(f)}
        assert bmap["R1"]["value"] == "26.85" and bmap["R1"]["unit"] == "degC", bmap["R1"]
        assert bmap["R2"]["value"] == "0.5" and bmap["R2"]["unit"] == "mg/L", bmap["R2"]
        assert "AMBIGUOUS_UNIT_NO_MOLAR_MASS" in bmap["R3"]["_qc_flags"], bmap["R3"]

        # Coordinate-accurate sparse XLSX test
        in_x, work_x, out_x = root / "in_x", root / "work_x", root / "out_x"
        in_x.mkdir(); work_x.mkdir(); out_x.mkdir()
        _make_sparse_xlsx(in_x / "sparse.xlsx")
        (in_x / "case.json").write_text(json.dumps({
            "case_id": "self-test-xlsx",
            "primary_keys": ["sample_id"],
            "output_contract": {"required_fields": ["case_id", "summary_metrics", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "inspect_cleaning_case.py"), "--input-dir", str(in_x), "--out-dir", str(work_x)])
        run([sys.executable, str(SCRIPTS / "run_cleaning_pipeline.py"), "--profile", str(work_x / "cleaning_profile.json"), "--out-dir", str(out_x)])
        with (out_x / "cleaned_data.csv").open("r", encoding="utf-8", newline="") as f:
            xmap = {r["sample_id"]: r for r in csv.DictReader(f)}
        # B2 was skipped in XLSX; conc MUST be "" and ph MUST be "7.4" (NOT shifted left!)
        assert xmap["X-1"]["conc"] == "" and xmap["X-1"]["ph"] == "7.4", xmap["X-1"]

        # ===== 4 Negative Guards =====
        # (a) Tampered report count -> rc=1
        bad_rep = work_a / "bad_report.md"
        bad_rep.write_text((out_a / "data_quality_report.md").read_text(encoding="utf-8").replace("`rows_cleaned`: 7", "`rows_cleaned`: 99"), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "audit_cleaning_output.py"), "--profile", str(work_a / "cleaning_profile.json"),
             "--cleaned", str(out_a / "cleaned_data.csv"), "--log", str(out_a / "cleaning_log.json"),
             "--report", str(bad_rep), "--result", str(out_a / "result.json")], expect=1)

        # (b) Silently imputed <LOD -> 0 -> rc=1
        bad_csv = work_a / "bad_imputed.csv"
        bad_csv.write_text((out_a / "cleaned_data.csv").read_text(encoding="utf-8").replace("S-003,,mg/L,7", "S-003,0,mg/L,7"), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "audit_cleaning_output.py"), "--profile", str(work_a / "cleaning_profile.json"),
             "--cleaned", str(bad_csv), "--log", str(out_a / "cleaning_log.json"),
             "--report", str(out_a / "data_quality_report.md"), "--result", str(out_a / "result.json")], expect=1)

        # (c) Tampered non-reversible unit_conversion_map.json -> rc=1
        bad_umap = work_a / "bad_umap.json"
        umap_data = json.loads((out_a / "unit_conversion_map.json").read_text(encoding="utf-8"))
        umap_data["conversions"][0]["after_value"] = 99999.0
        bad_umap.write_text(json.dumps(umap_data), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "audit_cleaning_output.py"), "--profile", str(work_a / "cleaning_profile.json"),
             "--cleaned", str(out_a / "cleaned_data.csv"), "--log", str(out_a / "cleaning_log.json"),
             "--report", str(out_a / "data_quality_report.md"), "--result", str(out_a / "result.json"),
             "--unit-map", str(bad_umap)], expect=1)

        # (d) Residual mojibake injected into cleaned CSV -> rc=1
        bad_moji = work_a / "bad_moji.csv"
        bad_moji.write_text((out_a / "cleaned_data.csv").read_text(encoding="utf-8").replace("mg/L", "Âµg/mL", 1), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "audit_cleaning_output.py"), "--profile", str(work_a / "cleaning_profile.json"),
             "--cleaned", str(bad_moji), "--log", str(out_a / "cleaning_log.json"),
             "--report", str(out_a / "data_quality_report.md"), "--result", str(out_a / "result.json")], expect=1)

    print("ALL DATA-CLEANING-QC-PIPELINE V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
