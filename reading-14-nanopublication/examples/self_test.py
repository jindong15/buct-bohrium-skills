#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for reading-14-nanopublication."""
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
            "case_id": "self-test-r14",
            "doi": "10.1000/np.demo",
            "title": "Demo Paper on Brominated PDI Photosensitizers",
            "authors": ["A. Researcher"],
            "year": 2025,
            "output_contract": {"required_fields": ["nanopublications", "trig_path", "jsonld_path"]},
        }), encoding="utf-8")
        (in_dir / "paper.json").write_text(json.dumps({
            "source_id": "paper_np",
            "paragraphs": [
                {"paragraph_id": "p1", "section": "Results", "text": "Bromine substitution on PDI 9d increased triplet quantum yield to 18 +/- 1% in toluene, whereas fluorescence intensity decreased."},
                {"paragraph_id": "p2", "section": "Discussion", "text": "Prior work [12] reported that heavy-atom substitution enhances intersystem crossing in organic dyes."},
            ]
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "ingest_paper_sources.py"), "--input-dir", str(in_dir), "--out-dir", str(work)])

        # Decomposed into 2 atomic claims + 1 cited claim
        nps = {"nanopublications": [
            {
                "nanopub_id": "np_001",
                "assertion": {"subject": "Bromine substitution on PDI 9d", "predicate": "increases", "object": "triplet quantum yield (18 +/- 1%)", "conditions": "in toluene", "polarity": "positive", "claim_text": "Bromine substitution on PDI 9d increases triplet quantum yield to 18 +/- 1% in toluene."},
                "evidence": {"evidence_type": "direct_experimental", "source_id": "paper_np", "paragraph_id": "p1", "quote": "Bromine substitution on PDI 9d increased triplet quantum yield to 18 +/- 1% in toluene"},
                "provenance": {"paper_title": "Demo Paper on Brominated PDI Photosensitizers", "authors": ["A. Researcher"], "year": 2025, "doi": "10.1000/np.demo"},
            },
            {
                "nanopub_id": "np_002",
                "assertion": {"subject": "Bromine substitution on PDI 9d", "predicate": "decreases", "object": "fluorescence intensity", "conditions": "in toluene", "polarity": "negative", "claim_text": "Bromine substitution on PDI 9d decreases fluorescence intensity in toluene."},
                "evidence": {"evidence_type": "direct_experimental", "source_id": "paper_np", "paragraph_id": "p1", "quote": "whereas fluorescence intensity decreased."},
                "provenance": {"paper_title": "Demo Paper on Brominated PDI Photosensitizers", "authors": ["A. Researcher"], "year": 2025, "doi": "10.1000/np.demo"},
            },
            {
                "nanopub_id": "np_003",
                "assertion": {"subject": "heavy-atom substitution", "predicate": "increases", "object": "intersystem crossing in organic dyes", "conditions": "cited prior work [12]", "polarity": "positive", "claim_text": "Heavy-atom substitution enhances intersystem crossing in organic dyes (cited claim)."},
                "evidence": {"evidence_type": "cited_claim", "source_id": "paper_np", "paragraph_id": "p2", "quote": "heavy-atom substitution enhances intersystem crossing in organic dyes"},
                "provenance": {"paper_title": "Demo Paper on Brominated PDI Photosensitizers", "authors": ["A. Researcher"], "year": 2025, "doi": "10.1000/np.demo"},
            },
        ]}
        (work / "nps.json").write_text(json.dumps(nps, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-r14", "status": "success",
            "nanopublications": nps["nanopublications"],
            "trig_path": "nanopublications.trig", "jsonld_path": "nanopublications.jsonld",
            "sources": [{"source_id": "paper_np"}], "uncertainty": [], "change_records": [],
        }, indent=2), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "nanopub_build_and_validate.py"),
             "--source-index", str(work / "source_index.json"), "--nanopubs", str(work / "nps.json"),
             "--export-dir", str(out), "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)
        assert (out / "nanopublications.trig").is_file()
        assert "np:hasAssertion" in (out / "nanopublications.trig").read_text(encoding="utf-8")
        assert (out / "nanopublications.jsonld").is_file()

        # Negative test: overbroad paragraph dump (>280 chars) caught!
        bad = json.loads(json.dumps(nps))
        bad["nanopublications"][0]["assertion"]["claim_text"] = "Sentence one says A. Sentence two says B. Sentence three says C. " * 8
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "nanopub_build_and_validate.py"),
             "--source-index", str(work / "source_index.json"), "--nanopubs", str(work / "bad.json"),
             "--export-dir", str(work / "bad_out")], expect=1)

    print("ALL READING-14 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
