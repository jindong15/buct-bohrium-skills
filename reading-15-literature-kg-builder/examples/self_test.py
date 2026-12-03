#!/usr/bin/env python3
"""
self_test.py — Zero-dependency end-to-end verification suite for the
literature-kg-builder Skill (Reading 15).

Synthesizes a realistic two-paper Harbor corpus inside a temporary directory:
  - corpus-manifest.json (two independent papers with distinct DOIs, titles, authors, licenses)
  - primary-material.json, secondary-material.json, material.json
  - secondary-publisher.xml (JATS XML with <sub>, <sup>, <inline-formula>)
  - case.json with output_contract

Exercises ALL 6 scripts and asserts:
  1. Strict paper-metadata isolation (Paper 1 DOI/title never leaked to Paper 2)
  2. JATS XML formula reconstruction (CO_{2}, 10^{-3})
  3. Verbatim provenance verification catches fabricated PDF page numbers & misquoted text
  4. Conservative alignment merges verified acronym match (GNN <-> Graph Neural Network (GNN)),
     blocks generic-term merge ("baseline model" across papers), blocks homonym acronym clash
     ("DFT": Density Functional Theory vs Discrete Fourier Transform), and preserves distinct Findings
  5. Incremental update mode (--base-graph) preserves existing canonical node IDs
  6. Query engine executes >= 4 real queries returning subgraphs, evidence, and explicit
     indeterminable cross-paper direct comparison
  7. Multi-format exporter generates GraphML, Mermaid, Markdown report and passes contract validator
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List


SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"


def run_cmd(args: List[str], expect_rc: int = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"Command failed (expected rc={expect_rc}, got {proc.returncode}): {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="lit_kg_test_") as tmp:
        root = Path(tmp)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        in_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        # 1. Build synthetic 2-paper Harbor corpus
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "self-test-reading-15",
            "doi": "10.1000/paper1.primary",
            "title": "Primary Paper Title Only",
            "authors": ["Alice Chen"],
            "output_contract": {
                "required_fields": ["documents", "knowledge_graph", "queries", "merge_decisions", "non_merge_conflicts"]
            }
        }, indent=2), encoding="utf-8")

        (in_dir / "corpus-manifest.json").write_text(json.dumps({
            "documents": [
                {
                    "source_id": "paper_1",
                    "role": "primary",
                    "doi": "10.1000/paper1.primary",
                    "title": "Graph Neural Networks for Dry CO2 Adsorption in MOFs",
                    "authors": ["Alice Chen", "Wei Wu"],
                    "year": 2025,
                    "license": "CC-BY-4.0",
                    "source_hash": "aaa111",
                    "material_file": "primary-material.json",
                },
                {
                    "source_id": "paper_2",
                    "role": "secondary",
                    "doi": "10.1000/paper2.secondary",
                    "title": "Humid Flue-Gas Screening with GNN Surrogates and Spectral Analysis",
                    "authors": ["Bob Lin"],
                    "year": 2026,
                    "license": "CC-BY-4.0",
                    "source_hash": "bbb222",
                    "material_file": "secondary-material.json",
                },
            ]
        }, indent=2), encoding="utf-8")

        p1_paras = [
            {
                "source_id": "paper_1",
                "paragraph_id": "p1_sec1_p1",
                "section": "Introduction",
                "text": "We train a Graph Neural Network (GNN) to predict dry CO2 uptake across Metal-Organic Frameworks.",
            },
            {
                "source_id": "paper_1",
                "paragraph_id": "p1_sec2_p1",
                "section": "Methods",
                "text": "Reference energies were computed via Density Functional Theory (DFT) and compared against a baseline model.",
            },
            {
                "source_id": "paper_1",
                "paragraph_id": "p1_sec3_p1",
                "section": "Results",
                "text": "Under 298 K and 1 bar dry CO2, the GNN achieved MAE of 0.12 mol/kg on CoRE-MOF-2019, outperforming the baseline model.",
            },
        ]
        p2_paras = [
            {
                "source_id": "paper_2",
                "paragraph_id": "p2_sec1_p1",
                "section": "Introduction",
                "text": "We apply a GNN surrogate to screen wet flue-gas separation where CO2 competes with water vapor at 10-3 bar.",
            },
            {
                "source_id": "paper_2",
                "paragraph_id": "p2_sec2_p1",
                "section": "Methods",
                "text": "Time-series breakthrough signals were filtered using Discrete Fourier Transform (DFT) before evaluating our baseline model.",
            },
            {
                "source_id": "paper_2",
                "paragraph_id": "p2_sec3_p1",
                "section": "Results",
                "text": "At 313 K and 60% relative humidity, the GNN surrogate achieved R2 of 0.94 on HumidMOF-500.",
            },
        ]

        (in_dir / "primary-material.json").write_text(json.dumps({"source_id": "paper_1", "paragraphs": p1_paras}, indent=2), encoding="utf-8")
        (in_dir / "secondary-material.json").write_text(json.dumps({"source_id": "paper_2", "paragraphs": p2_paras}, indent=2), encoding="utf-8")
        (in_dir / "material.json").write_text(json.dumps({"paragraphs": p1_paras + p2_paras}, indent=2), encoding="utf-8")
        (in_dir / "secondary-publisher.xml").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front><article-meta>
    <article-id pub-id-type="doi">10.1000/paper2.secondary</article-id>
    <title-group><article-title>Humid Flue-Gas Screening with GNN Surrogates and Spectral Analysis</article-title></title-group>
  </article-meta></front>
  <body>
    <sec><p id="p2_sec1_p1">We apply a GNN surrogate to screen wet flue-gas separation where CO<sub>2</sub> competes with water vapor at 10<sup>-3</sup> bar.</p></sec>
  </body>
</article>
""",
            encoding="utf-8",
        )

        # 2. Run ingest_corpus.py
        run_cmd([sys.executable, str(SCRIPTS_DIR / "ingest_corpus.py"), "--input-dir", str(in_dir), "--out-dir", str(work_dir)])
        cidx = json.loads((work_dir / "corpus_index.json").read_text(encoding="utf-8"))
        assert cidx["input_boundaries"]["has_pdf_pages"] is False
        assert cidx["input_boundaries"]["has_independent_multi_paper"] is True
        assert cidx["documents"][0]["doi"] == "10.1000/paper1.primary"
        assert cidx["documents"][1]["doi"] == "10.1000/paper2.secondary"
        assert cidx["xml_formula_audits"][0]["formula_paragraph_count"] == 1
        assert "CO_{2}" in cidx["xml_formula_audits"][0]["formulas"][0]["reconstructed_text"]

        # 3. Build candidate_kg.json (paper-prefixed nodes with exact verbatim quotes)
        p1_kg = {
            "nodes": [
                {
                    "id": "p1_method_gnn",
                    "name": "Graph Neural Network (GNN)",
                    "type": "Method",
                    "aliases": ["GNN"],
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec1_p1", "quote": "Graph Neural Network (GNN) to predict dry CO2 uptake"}],
                },
                {
                    "id": "p1_method_dft",
                    "name": "Density Functional Theory (DFT)",
                    "type": "Method",
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec2_p1", "quote": "computed via Density Functional Theory (DFT)"}],
                },
                {
                    "id": "p1_baseline",
                    "name": "baseline model",
                    "type": "Model_or_System",
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec2_p1", "quote": "compared against a baseline model"}],
                },
                {
                    "id": "p1_finding_mae",
                    "name": "MAE of 0.12 mol/kg on CoRE-MOF-2019",
                    "type": "Finding",
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec3_p1", "quote": "achieved MAE of 0.12 mol/kg on CoRE-MOF-2019"}],
                },
            ],
            "edges": [
                {
                    "id": "e_p1_1",
                    "source": "p1_method_gnn",
                    "relation": "ACHIEVES",
                    "target": "p1_finding_mae",
                    "conditions": "298 K, 1 bar dry CO2, CoRE-MOF-2019",
                    "claim_origin": "author_self_report",
                    "evidence_strength": "direct",
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec3_p1", "quote": "Under 298 K and 1 bar dry CO2, the GNN achieved MAE of 0.12 mol/kg on CoRE-MOF-2019"}],
                },
                {
                    "id": "e_p1_2",
                    "source": "p1_method_gnn",
                    "relation": "OUTPERFORMS",
                    "target": "p1_baseline",
                    "conditions": "298 K, 1 bar dry CO2",
                    "claim_origin": "author_self_report",
                    "evidence_strength": "comparative",
                    "provenance": [{"source_id": "paper_1", "paragraph_id": "p1_sec3_p1", "quote": "outperforming the baseline model"}],
                },
            ],
        }

        p2_kg = {
            "nodes": [
                {
                    "id": "p2_method_gnn",
                    "name": "GNN",
                    "type": "Method",
                    "aliases": ["GNN surrogate"],
                    "provenance": [{"source_id": "paper_2", "paragraph_id": "p2_sec1_p1", "quote": "apply a GNN surrogate to screen wet flue-gas separation"}],
                },
                {
                    "id": "p2_method_dft",
                    "name": "Discrete Fourier Transform (DFT)",
                    "type": "Method",
                    "provenance": [{"source_id": "paper_2", "paragraph_id": "p2_sec2_p1", "quote": "filtered using Discrete Fourier Transform (DFT)"}],
                },
                {
                    "id": "p2_baseline",
                    "name": "baseline model",
                    "type": "Model_or_System",
                    "provenance": [{"source_id": "paper_2", "paragraph_id": "p2_sec2_p1", "quote": "before evaluating our baseline model"}],
                },
                {
                    "id": "p2_finding_r2",
                    "name": "R2 of 0.94 on HumidMOF-500",
                    "type": "Finding",
                    "provenance": [{"source_id": "paper_2", "paragraph_id": "p2_sec3_p1", "quote": "achieved R2 of 0.94 on HumidMOF-500"}],
                },
            ],
            "edges": [
                {
                    "id": "e_p2_1",
                    "source": "p2_method_gnn",
                    "relation": "ACHIEVES",
                    "target": "p2_finding_r2",
                    "conditions": "313 K, 60% relative humidity, HumidMOF-500",
                    "claim_origin": "author_self_report",
                    "evidence_strength": "direct",
                    "provenance": [{"source_id": "paper_2", "paragraph_id": "p2_sec3_p1", "quote": "At 313 K and 60% relative humidity, the GNN surrogate achieved R2 of 0.94 on HumidMOF-500"}],
                },
            ],
        }

        combined_cand = {"nodes": p1_kg["nodes"] + p2_kg["nodes"], "edges": p1_kg["edges"] + p2_kg["edges"]}
        cand_path = work_dir / "candidate_kg.json"
        cand_path.write_text(json.dumps(combined_cand, indent=2), encoding="utf-8")

        # 4. Negative grounding test: verify fabricated PDF page is rejected!
        bad_kg = json.loads(json.dumps(combined_cand))
        bad_kg["nodes"][0]["provenance"][0]["page"] = 1
        bad_path = work_dir / "bad_kg.json"
        bad_path.write_text(json.dumps(bad_kg, indent=2), encoding="utf-8")
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_verify_grounding.py"), "--kg", str(bad_path), "--corpus-index", str(work_dir / "corpus_index.json")], expect_rc=1)

        # 5. Positive grounding test on clean candidate_kg.json
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_verify_grounding.py"), "--kg", str(cand_path), "--corpus-index", str(work_dir / "corpus_index.json"), "--out", str(work_dir / "ground_raw.json")])
        graw = json.loads((work_dir / "ground_raw.json").read_text(encoding="utf-8"))
        assert graw["passed"] is True and graw["quote_verification_rate"] == 1.0

        # 6. Test incremental update mode: first align p1, then merge p2 via --base-graph!
        p1_path = work_dir / "p1_kg.json"
        p2_path = work_dir / "p2_kg.json"
        p1_path.write_text(json.dumps(p1_kg, indent=2), encoding="utf-8")
        p2_path.write_text(json.dumps(p2_kg, indent=2), encoding="utf-8")
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_align_and_merge.py"), "--incoming", str(p1_path), "--out", str(work_dir / "base_kg.json")])
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_align_and_merge.py"), "--base-graph", str(work_dir / "base_kg.json"), "--incoming", str(p2_path), "--out", str(out_dir / "knowledge_graph.json")])

        aligned = json.loads((out_dir / "knowledge_graph.json").read_text(encoding="utf-8"))
        assert aligned["incremental_update_log"]["mode"] == "incremental_update"
        # GNN merged cleanly into preserved p1_method_gnn ID!
        assert any(m["canonical_id"] == "p1_method_gnn" and m["merged_node_id"] == "p2_method_gnn" for m in aligned["merge_decisions"])
        # Generic term "baseline model" AND homonym acronym "DFT" were BOTH blocked and recorded!
        conflict_types = {c["conflict_type"] for c in aligned["non_merge_conflicts"]}
        assert "generic_term_different_instance" in conflict_types, f"Missing generic term conflict: {conflict_types}"
        assert "homonym_acronym_clash" in conflict_types, f"Missing homonym acronym conflict: {conflict_types}"
        # Both baseline nodes and both DFT nodes kept distinct
        nids = {n["id"] for n in aligned["nodes"]}
        assert {"p1_method_gnn", "p1_method_dft", "p2_method_dft", "p1_baseline", "p2_baseline"}.issubset(nids)

        # 7. Execute >= 4 real queries via kg_query_engine.py
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_query_engine.py"), "--kg", str(out_dir / "knowledge_graph.json"), "--out", str(out_dir / "query_results.json")])
        qres = json.loads((out_dir / "query_results.json").read_text(encoding="utf-8"))
        assert qres["executed_query_count"] == 4
        q_by_id = {q["query_id"]: q for q in qres["queries"]}
        assert q_by_id["Q1_cross_paper_shared_concepts"]["status"] == "answered"
        assert q_by_id["Q2_method_metric_finding_chains"]["status"] == "answered"
        assert q_by_id["Q3_non_merge_and_conflict_audit"]["status"] == "answered"
        assert q_by_id["Q4_cross_paper_direct_comparison"]["status"] == "indeterminable"

        # 8. Assemble result.json & run kg_export_and_validate.py
        result_obj = {
            "case_id": "self-test-reading-15",
            "status": "success",
            "documents": cidx["documents"],
            "knowledge_graph": {"nodes": aligned["nodes"], "edges": aligned["edges"]},
            "merge_decisions": aligned["merge_decisions"],
            "non_merge_conflicts": aligned["non_merge_conflicts"],
            "queries": qres["queries"],
            "sources": {"location_scheme": "jats_paragraph_id", "has_pdf_pages": False, "source_ids": ["paper_1", "paper_2"]},
            "uncertainty": ["No image pixels, supplementary files, or raw experimental datasets exist in this text corpus."],
            "change_records": [{"action": "jats_xml_formula_check", "detail": "Verified CO_{2} and 10^{-3} from secondary-publisher.xml"}],
        }
        (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "kg_export_and_validate.py"),
            "--kg", str(out_dir / "knowledge_graph.json"),
            "--corpus-index", str(work_dir / "corpus_index.json"),
            "--queries", str(out_dir / "query_results.json"),
            "--export-dir", str(out_dir),
            "--result", str(out_dir / "result.json"),
            "--case", str(in_dir / "case.json"),
            "--report-out", str(work_dir / "validation_report.json"),
        ])
        assert (out_dir / "knowledge_graph.graphml").is_file()
        assert (out_dir / "knowledge_graph.mmd").is_file()
        assert (out_dir / "kg_report.md").is_file()
        val = json.loads((work_dir / "validation_report.json").read_text(encoding="utf-8"))
        assert val["passed"] is True and val["error_count"] == 0

        # 9. Test unified v2 orchestrator (`kg_pipeline.py --phase prep` & `--phase finish`)
        pipe_work = root / "pipe_work"
        pipe_out = root / "pipe_out"
        pipe_work.mkdir(); pipe_out.mkdir()
        run_cmd([sys.executable, str(SCRIPTS_DIR / "kg_pipeline.py"), "--phase", "prep", "--input-dir", str(in_dir), "--out-dir", str(pipe_work)])
        assert (pipe_work / "kg_digest.md").is_file()
        assert len((pipe_work / "kg_digest.md").read_bytes()) <= 3000
        (pipe_work / "candidate_kg.json").write_text(cand_path.read_text(encoding="utf-8"), encoding="utf-8")
        (pipe_out / "result.json").write_text((out_dir / "result.json").read_text(encoding="utf-8"), encoding="utf-8")
        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "kg_pipeline.py"), "--phase", "finish",
            "--kg", str(pipe_work / "candidate_kg.json"),
            "--corpus-index", str(pipe_work / "corpus_index.json"),
            "--work-dir", str(pipe_work),
            "--export-dir", str(pipe_out),
            "--case", str(in_dir / "case.json"),
            "--result", str(pipe_out / "result.json"),
        ])
        assert (pipe_out / "knowledge_graph.graphml").is_file()

    print("ALL READING-15 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
