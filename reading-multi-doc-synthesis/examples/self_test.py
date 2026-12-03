#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for reading-multi-doc-synthesis."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run(args, expect=0):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=False)
    if p.returncode != expect:
        raise AssertionError(f"Expected rc={expect}, got {p.returncode}: {args}\n{p.stdout}\n{p.stderr}")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        in_dir, work, out = root / "in", root / "work", root / "out"
        in_dir.mkdir(); work.mkdir(); out.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-95061011",
            "output_contract": {"required_fields": ["case_id", "comparison_matrix", "comparability_checks", "conflict_analyses", "status", "sources", "uncertainty"]},
        }), encoding="utf-8")
        (in_dir / "comparison-workorder.json").write_text(json.dumps({
            "task": "Compare photocatalytic degradation performance across studies",
            "required_axes": ["task", "metric", "units", "material", "pollutant", "budget"],
        }), encoding="utf-8")
        (in_dir / "corpus.json").write_text(json.dumps({
            "documents": [
                {"source_document_id": "doc_A", "paragraphs": [{"paragraph_id": "docA_p1", "text": "TiO2-Cu degraded 92% Rhodamine B in 60 min under 300 W Xe lamp; stability not reported."}]},
                {"source_document_id": "doc_B", "paragraphs": [{"paragraph_id": "docB_p1", "text": "g-C3N4 achieved rate constant 0.045 min^-1 for Methylene Blue degradation under 50 W LED (120 min)."}]},
            ]
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "ingest_multi_docs.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])
        digest = (work / "multi_doc_digest.md").read_text(encoding="utf-8")
        assert "doc_A" in digest and "doc_B" in digest and len(digest.encode("utf-8")) <= 3000

        good = {
            "case_id": "self-test-95061011",
            "comparison_matrix": [
                {
                    "source_document_id": "doc_A", "paragraph_id": "docA_p1",
                    "verbatim_quote": "TiO2-Cu degraded 92% Rhodamine B",
                    "task": "photocatalytic_dye_degradation", "material": "TiO2-Cu", "pollutant": "Rhodamine B",
                    "metric": "removal_efficiency", "value": "92%", "budget": "300 W Xe lamp, 60 min",
                    "stability_cycles": "not_reported",
                },
                {
                    "source_document_id": "doc_B", "paragraph_id": "docB_p1",
                    "verbatim_quote": "g-C3N4 achieved rate constant 0.045 min^-1 for Methylene Blue",
                    "task": "photocatalytic_dye_degradation", "material": "g-C3N4", "pollutant": "Methylene Blue",
                    "metric": "apparent_rate_constant", "value": "0.045 min^-1", "budget": "50 W LED, 120 min",
                    "stability_cycles": "not_reported",
                },
            ],
            "comparability_checks": [
                {
                    "pair": ["doc_A", "doc_B"],
                    "axes": {"task": True, "material": False, "pollutant": False, "metric": False, "units": False, "budget": False},
                    "comparable": False,
                    "reason": "Different target dyes (Rhodamine B vs Methylene Blue), different metrics/units (% vs min^-1), and different light budgets; cannot pool.",
                }
            ],
            "conflict_analyses": [],
            "status": "success",
            "sources": [{"source_document_id": "doc_A"}, {"source_document_id": "doc_B"}],
            "uncertainty": ["doc_A stability_cycles not_reported"],
            "change_records": [],
        }
        (out / "result.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_synthesis_matrix.py"),
             "--index", str(work / "corpus_paragraphs.json"), "--result", str(out / "result.json"),
             "--case", str(in_dir / "case.json")], expect=0)

        # Negative test: single-paper collapse & missing comparability_checks MUST fail rc=1
        bad = {"case_id": "self-test-95061011", "comparison_matrix": [good["comparison_matrix"][0]], "status": "success", "sources": [], "uncertainty": []}
        (work / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "verify_synthesis_matrix.py"),
             "--index", str(work / "corpus_paragraphs.json"), "--result", str(work / "bad.json"),
             "--case", str(in_dir / "case.json")], expect=1)

    print("ALL MULTI-DOC-SYNTHESIS SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
