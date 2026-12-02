#!/usr/bin/env python3
"""Zero-dependency self-test for writing-19-mindmap."""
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
            "case_id": "self-test-w19",
            "output_contract": {"required_fields": ["mindmap_json", "exported_files"]},
        }), encoding="utf-8")
        (in_dir / "paper.md").write_text("# CO2 Capture Membranes\n## Methods\nPIM-1 synthesis.\n## Results\nCO2 permeability 3800 Barrer.\n", encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "mindmap_toolkit.py"), "--mode", "inspect", "--input-dir", str(in_dir), "--out-dir", str(work)])
        assert (work / "mindmap_digest.md").is_file()

        good_mm = {
            "title": "CO2 Capture Membranes",
            "nodes": [
                {"id": "root", "parent_id": None, "label": "CO2 Capture Membranes"},
                {"id": "m", "parent_id": "root", "label": "Methods: PIM-1 Synthesis", "epistemic_type": "fact", "source_anchor": "paper.md#Methods"},
                {"id": "r", "parent_id": "root", "label": "Results: 3800 Barrer", "epistemic_type": "fact", "source_anchor": "paper.md#Results"},
            ],
            "cross_links": [{"from_id": "m", "to_id": "r", "relation": "supports", "evidence_anchor": "paper.md"}],
        }
        (work / "mm.json").write_text(json.dumps(good_mm, indent=2), encoding="utf-8")
        (out / "result.json").write_text(json.dumps({
            "case_id": "self-test-w19", "status": "success",
            "mindmap_json": good_mm, "exported_files": ["mindmap.md", "mindmap.mmd", "mindmap.opml", "mindmap_preview.svg"],
            "sources": [{"file": "paper.md"}], "uncertainty": [], "change_records": [{"action": "compiled_mindmap"}],
        }), encoding="utf-8")

        run([sys.executable, str(SCRIPTS / "mindmap_toolkit.py"), "--mode", "compile-and-verify",
             "--mindmap", str(work / "mm.json"), "--export-dir", str(out),
             "--result", str(out / "result.json"), "--case", str(in_dir / "case.json")], expect=0)
        for fn in ("mindmap.md", "mindmap.mmd", "mindmap.opml", "mindmap_preview.svg"):
            assert (out / fn).is_file() and (out / fn).stat().st_size > 20, fn

        # Negative test: dangling cross-link + missing source_anchor caught!
        bad_mm = {"title": "Bad", "nodes": [{"id": "root", "parent_id": None, "label": "Root"}, {"id": "n1", "parent_id": "root", "label": "No Anchor", "epistemic_type": "fact"}], "cross_links": [{"from_id": "n1", "to_id": "ghost", "relation": "supports"}]}
        (work / "bad.json").write_text(json.dumps(bad_mm), encoding="utf-8")
        run([sys.executable, str(SCRIPTS / "mindmap_toolkit.py"), "--mode", "compile-and-verify", "--mindmap", str(work / "bad.json"), "--export-dir", str(work / "bad_out")], expect=1)

    print("ALL WRITING-19 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
