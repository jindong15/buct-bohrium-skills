#!/usr/bin/env python3
"""Zero-dependency end-to-end self-test for writing-08-intro-related-work (v2)."""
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
            "case_id": "self-test-w08-v2",
            "output_contract": {"required_fields": ["manuscript_text", "related_work_taxonomy", "gap_derivation", "contributions_map"]},
        }), encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            "@article{zhao2014,\n  author={Zhao, P.},\n  title={ICG nanoparticles},\n  year={2014}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "extra.ris").write_text(
            "TY  - JOUR\nID  - cheng2017\nAU  - Cheng, C.\nTI  - Nanographenes in biomedicine\nPY  - 2017\nER  - \n",
            encoding="utf-8",
        )
        (in_dir / "notes.md").write_text("Our Table 1 shows 52% PCE at 808 nm.\n[1] Wang et al. (2021) Photothermal dyes.\n", encoding="utf-8")

        digest_p = work / "evidence_digest.md"
        run([
            sys.executable, str(SCRIPTS / "intro_evidence_auditor.py"),
            "--mode", "index", "--input-dir", str(in_dir),
            "--digest-out", str(digest_p), "--out", str(work / "bank.json"),
        ])
        bank = json.loads((work / "bank.json").read_text(encoding="utf-8"))
        assert "zhao2014" in bank["available_citation_keys"]
        assert "cheng2017" in bank["available_citation_keys"]
        assert "ref_1" in bank["available_citation_keys"]
        assert "Table 1" in bank["indexed_artifacts"]
        assert digest_p.is_file() and len(digest_p.read_bytes()) <= 3000

        manuscript_text = (
            "Effective photoacoustic cancer theranostics requires chromophores combining deep-tissue NIR absorption with high photostability. "
            "Existing organic small-molecule dyes such as ICG suffer severe photobleaching under continuous irradiation [@zhao2014]. "
            "Conversely, inorganic nanographenes offer strong photostability but face unresolved biodegradability concerns [@cheng2017]. "
            "To bridge this gap, we introduce rylenecarboximide nanoparticles achieving 52% PCE and verified clearance in Table 1."
        )
        ms_path = out / "intro_and_related_work.md"
        ms_path.write_text(manuscript_text + "\n", encoding="utf-8")

        good_meta = {
            "manuscript_text": manuscript_text,
            "related_work_taxonomy": [
                {"group_name": "Organic small-molecule dyes", "cited_keys": ["zhao2014"], "shared_limitations": "Severe photobleaching in vivo."},
                {"group_name": "Carbon nanographenes", "cited_keys": ["cheng2017"], "shared_limitations": "Uncertain long-term biodegradability."},
            ],
            "gap_derivation": {"gap_statement": "Neither route simultaneously achieves photostability and defined biocompatibility.", "derived_from_keys": ["zhao2014", "cheng2017"]},
            "contributions_map": [{"contribution": "Synthesized photostable NIR rylenecarboximide nanoparticles achieving 52% PCE.", "evidence_source": "Table 1 & Section 3 experiments", "verified_in_input": True}],
        }
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w08-v2", "status": "success", **good_meta,
            "sources": [{"file": "refs.bib"}, {"file": "extra.ris"}], "uncertainty": [], "change_records": [],
        }, indent=2), encoding="utf-8")

        # Verify direct --manuscript + --result mode (without --bundle!)
        run([
            sys.executable, str(SCRIPTS / "intro_evidence_auditor.py"), "--mode", "verify",
            "--evidence-bank", str(work / "bank.json"), "--manuscript", str(ms_path),
            "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
            "--out", str(work / "ok.json"),
        ], expect=0)

        # Chronological laundry-list warning check
        chrono_ms = work / "chrono.md"
        chrono_ms.write_text(
            "In 2019, organic dyes were tested [@zhao2014]. In 2020, carbon probes emerged [@cheng2017]. In 2021, newer hybrids appeared. Our Table 1 reaches 52% PCE.\n",
            encoding="utf-8",
        )
        run([
            sys.executable, str(SCRIPTS / "intro_evidence_auditor.py"), "--mode", "verify",
            "--evidence-bank", str(work / "bank.json"), "--manuscript", str(chrono_ms),
            "--result", str(out / "result.json"), "--case", str(in_dir / "case.json"),
            "--out", str(work / "chrono_rep.json"),
        ], expect=0)
        chrono_rep = json.loads((work / "chrono_rep.json").read_text(encoding="utf-8"))
        assert any("chronological listing" in w for w in chrono_rep["warnings"]), chrono_rep["warnings"]

        # Negative test: hallucinated citation [@ghost2026] caught!
        bad = json.loads(json.dumps(good_meta))
        bad["manuscript_text"] += " Prior study [@ghost2026] confirmed this."
        (work / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        run([
            sys.executable, str(SCRIPTS / "intro_evidence_auditor.py"), "--mode", "verify",
            "--evidence-bank", str(work / "bank.json"), "--bundle", str(work / "bad.json"),
            "--out", str(work / "bad_rep.json"),
        ], expect=1)

    print("ALL WRITING-08 V2 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
