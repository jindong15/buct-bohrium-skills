#!/usr/bin/env python3
"""
self_test.py — Self-contained verification for exp-result-anomaly-interpreter (challenge-8354c69a).
Tests heterogeneous inputs:
  1. Multi-sheet .xlsx (with inlineStr cells) containing 1 numerical outlier row.
  2. Batch of 6 raw numerical trace CSVs containing 1 saturated + outlier peak trace.
  3. Companion .m MATLAB analysis script.
  4. Positive & negative 5-part result validation gates.
"""

from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import profile_experiment_data  # noqa: E402
import detect_trends_and_anomalies  # noqa: E402


def _write_inline_xlsx(path: Path) -> None:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    wb = f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns}"><sheets><sheet name="Assay_Main" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/><sheet name="Metadata" sheetId="2" r:id="rId2" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>'
    rows_data = [
        ["SampleID", "Response_mg_L"],
        ["S1", "10.1"],
        ["S2", "10.4"],
        ["S3", "9.8"],
        ["S4", "10.2"],
        ["S5", "9.9"],
        ["Sample_Outlier", "42.5"],
    ]
    row_xml = []
    for r_i, r in enumerate(rows_data, 1):
        cells = []
        for val in r:
            try:
                float(val)
                cells.append(f'<c><v>{val}</v></c>')
            except ValueError:
                cells.append(f'<c t="inlineStr"><is><t>{val}</t></is></c>')
        row_xml.append(f'<row r="{r_i}">{"".join(cells)}</row>')
    s1 = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}"><sheetData>{"".join(row_xml)}</sheetData></worksheet>'
    s2 = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}"><sheetData><row r="1"><c t="inlineStr"><is><t>Instrument_Batch</t></is></c><c t="inlineStr"><is><t>Batch_B</t></is></c></row></sheetData></worksheet>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/worksheets/sheet1.xml", s1)
        zf.writestr("xl/worksheets/sheet2.xml", s2)


def test_heterogeneous_profiler_and_anomaly_validator() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        inp, work = td / "input", td / "work"
        traces_dir = inp / "traces"
        traces_dir.mkdir(parents=True)
        work.mkdir()

        _write_inline_xlsx(inp / "assay_workbook.xlsx")
        (inp / "process_trace.m").write_text("% Thresholds\nsat_ceiling = 100.0;\nfilter_hz = 50;\n", encoding="utf-8")

        # 5 normal bending traces + 1 flatlined/saturated outlier trace
        for idx in range(1, 6):
            lines = [f"{t},{10.0 + idx * 0.2 + t * 0.5}" for t in range(12)]
            (traces_dir / f"trace_{idx:02d}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        sat_lines = [f"{t},100.0" for t in range(12)]  # saturated flatline!
        (traces_dir / "trace_06_bad.csv").write_text("\n".join(sat_lines) + "\n", encoding="utf-8")

        (inp / "case.json").write_text(
            json.dumps({"case_id": "exp-interp-test", "output_contract": {"required_fields": ["result_trends", "anomalies"]}}),
            encoding="utf-8",
        )
        (inp / "task.md").write_text("Interpret assay workbook + raw traces + MATLAB thresholds.\n", encoding="utf-8")

        inv = profile_experiment_data.profile_inputs(inp, work)
        assert inv["workbooks"][0]["sheet_count"] == 2
        assert len(inv["raw_traces"]) == 6
        assert inv["matlab_scripts"][0]["numeric_constants"][0]["name"] == "sat_ceiling"

        findings = detect_trends_and_anomalies.analyze_inventory(inv)
        anoms = findings["detected_anomalies"]
        assert any("Sample_Outlier" in a["id"] for a in anoms), f"Missed xlsx outlier: {anoms}"
        assert any("trace_06_bad" in a["id"] for a in anoms), f"Missed saturated trace: {anoms}"

        good_res = {
            "case_id": "exp-interp-test",
            "result": {
                "result_trends": ["Normal traces rise linearly with t; normal assay baseline clusters ~10.1 mg/L."],
                "anomalies": [
                    {"id": "row_7:Sample_Outlier", "source": "assay_workbook.xlsx::Assay_Main", "value": 42.5, "rule": "mad_z>=3.5"},
                    {"id": "traces/trace_06_bad.csv", "source": "traces/trace_06_bad.csv", "value": 100.0, "rule": "flatline/saturation"},
                ],
                "ranked_possible_causes": [
                    {
                        "rank": 1,
                        "hypothesis": "Sensor saturation / ADC clipping at sat_ceiling=100.0 and dilution error in Sample_Outlier",
                        "supporting_evidence": ["trace_06_bad held constant 100.0 matching sat_ceiling in process_trace.m"],
                        "excluding_evidence": ["Other 5 traces from same run did not hit 100.0 ceiling"],
                        "causation_caveat": "Correlation observed in data; physical sensor fault requires bench log confirmation.",
                    }
                ],
                "verification_steps": ["Check calibration log for Batch_B and raw ADC voltage on trace_06_bad.csv"],
                "follow_up_experiments": ["Repeat Sample_Outlier in triplicate with 2x dilution series"],
            },
            "uncertainty": ["Unit basis of trace amplitude not declared in CSV header"],
            "status": "success",
        }
        rep_ok = detect_trends_and_anomalies.validate_result(inv, good_res)
        assert rep_ok["passed"], f"Expected pass, got {rep_ok}"

        # Negative test: missing follow_up_experiments and missing anomaly source provenance
        bad_res = json.loads(json.dumps(good_res))
        del bad_res["result"]["follow_up_experiments"]
        bad_res["result"]["anomalies"] = [{"id": "Sample_Outlier", "value": 42.5}]
        rep_bad = detect_trends_and_anomalies.validate_result(inv, bad_res)
        assert not rep_bad["passed"] and rep_bad["error_count"] >= 2

    print("PASS: exp-result-anomaly-interpreter self_test verified inlineStr xlsx, trace saturation & 5-part validation.")


if __name__ == "__main__":
    test_heterogeneous_profiler_and_anomaly_validator()
