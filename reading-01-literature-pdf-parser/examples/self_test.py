#!/usr/bin/env python3
"""
self_test.py — Zero-dependency end-to-end verification suite for the
literature-pdf-parser Skill.

Synthesizes two minimal valid PDFs inside a temporary directory:
  1. A 3-page two-column scientific mini-paper containing:
     - Repeating running headers & bottom page numbers
     - Full-width title & abstract spanning both columns
     - Left-column & right-column blocks intentionally stored out of order in the PDF stream
       (verifying our multi-column reading-order reconstruction!)
     - Numbered section headings, display equation, figure caption, table caption,
       aligned tabular block, and references
  2. A mock encrypted PDF containing /Encrypt (verifying honest refusal!)

Runs env_probe.py, pdf_layout_parser.py, table_reconstructor.py, ocr_and_render.py,
and validate_contract.py end-to-end and asserts every invariant.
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


def _escape_pdf_text(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _make_bt(x: float, y: float, font: str, size: float, lines: List[str]) -> str:
    parts = [f"BT /{font} {size} Tf 1 0 0 1 {x:.1f} {y:.1f} Tm"]
    for idx, ln in enumerate(lines):
        if idx > 0:
            parts.append(f"0 -{size * 1.3:.1f} Td")
        parts.append(f"({_escape_pdf_text(ln)}) Tj")
    parts.append("ET")
    return "\n".join(parts)


def build_synthetic_pdf(out_path: Path, page_streams: List[str], encrypted: bool = False) -> None:
    """Write a minimal valid uncompressed PDF 1.4 file using pure Python stdlib."""
    objects: List[bytes] = []

    def add_obj(body: str) -> int:
        objects.append(body.encode("latin-1"))
        return len(objects)

    # Object 1: Catalog, Object 2: Pages (placeholders patched below)
    add_obj("<< /Type /Catalog /Pages 2 0 R >>")
    add_obj("PAGES_PLACEHOLDER")
    f1_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: List[int] = []
    for st in page_streams:
        st_bytes = st.encode("latin-1")
        content_id = add_obj(f"<< /Length {len(st_bytes)} >>\nstream\n{st}\nendstream")
        page_id = add_obj(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [ {kids} ] /Count {len(page_ids)} >>".encode("latin-1")

    encrypt_ref = ""
    if encrypted:
        enc_id = add_obj("<< /Filter /Standard /V 2 /R 3 /O (fake) /U (fake) /P -4 >>")
        encrypt_ref = f" /Encrypt {enc_id} 0 R"

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{i} 0 obj\n".encode("latin-1"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R{encrypt_ref} >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    out_path.write_bytes(bytes(buf))


def run_cmd(args: List[str], expect_rc: int = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"Command failed (expected rc={expect_rc}, got {proc.returncode}): {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="lit_pdf_parser_test_") as tmp:
        root = Path(tmp)
        pdf_path = root / "synthetic_paper.pdf"
        enc_pdf_path = root / "encrypted_paper.pdf"
        case_path = root / "case.json"
        work_dir = root / "work"
        out_dir = root / "output"
        out_dir.mkdir(parents=True, exist_ok=True)

        # Page 1: Spanning title + abstract, then RIGHT column written BEFORE LEFT column in PDF stream
        # to prove multi-column reading-order reconstruction actually reorders them!
        p1 = "\n".join([
            _make_bt(50, 760, "F1", 8, ["Journal of Synthetic Science Vol. 12 (2026)"]),
            _make_bt(60, 710, "F2", 16, ["Layout-Aware Polymer Membrane Characterization for CO2 Capture"]),
            _make_bt(120, 680, "F1", 10, ["Alice Zhang, Bob Li - Beijing University of Chemical Technology"]),
            _make_bt(60, 645, "F2", 11, ["Abstract"]),
            _make_bt(60, 625, "F1", 9.5, [
                "We evaluate microporous polymer membranes under realistic flue-gas conditions across three temperatures.",
                "Our benchmark verifies reading order, table structure, and formula anchoring with full traceability."
            ]),
            # Intentionally place RIGHT column first in raw stream
            _make_bt(330, 560, "F2", 11, ["2. Methodology"]),
            _make_bt(330, 535, "F1", 9.5, [
                "RIGHT_COL_FIRST: Permeability is computed from steady-state flux across the active layer.",
                "Measurements follow ASTM D1434 under 2 bar transmembrane pressure."
            ]),
            _make_bt(330, 480, "F1", 10, ["P_CO2 = D_CO2 * S_CO2   (1)"]),
            # Place LEFT column second in raw stream
            _make_bt(55, 560, "F2", 11, ["1. Introduction"]),
            _make_bt(55, 535, "F1", 9.5, [
                "LEFT_COL_FIRST: Carbon capture membranes demand simultaneous high permeability and selectivity.",
                "Prior surveys often scrambled two-column experimental tables during automated ingestion."
            ]),
            _make_bt(295, 30, "F1", 8, ["1"]),
        ])

        # Page 2: Repeating header + Table caption + aligned table + Figure caption
        p2 = "\n".join([
            _make_bt(50, 760, "F1", 8, ["Journal of Synthetic Science Vol. 12 (2026)"]),
            _make_bt(55, 700, "F2", 11, ["3. Results and Discussion"]),
            _make_bt(55, 675, "F1", 9.5, ["Table 1. Gas separation performance of tested polymer membranes."]),
            _make_bt(55, 645, "F1", 9.5, [
                "Membrane    CO2_Barrer    Selectivity",
                "PIM-1    3800    18.5",
                "PIM-1-NH2    4120    24.1"
            ]),
            _make_bt(55, 560, "F1", 9.5, ["Figure 1. Robeson upper-bound comparison of CO2/N2 separation."]),
            _make_bt(295, 30, "F1", 8, ["2"]),
        ])

        # Page 3: Repeating header + References
        p3 = "\n".join([
            _make_bt(50, 760, "F1", 8, ["Journal of Synthetic Science Vol. 12 (2026)"]),
            _make_bt(55, 700, "F2", 11, ["References"]),
            _make_bt(55, 675, "F1", 9.0, ["[1] Robeson, L. M. The upper bound revisited. J. Membr. Sci. 320 (2008): 390-400."]),
            _make_bt(55, 650, "F1", 9.0, ["[2] Budd, P. M. et al. Polymers of intrinsic microporosity. Adv. Mater. 16 (2004): 456-459."]),
            _make_bt(295, 30, "F1", 8, ["3"]),
        ])

        build_synthetic_pdf(pdf_path, [p1, p2, p3], encrypted=False)
        build_synthetic_pdf(enc_pdf_path, [p1], encrypted=True)

        case_path.write_text(json.dumps({
            "case_id": "self-test-reading-01",
            "pdf_path": str(pdf_path),
            "output_contract": {
                "required_fields": ["title", "sections", "tables", "equations", "references"]
            }
        }, indent=2), encoding="utf-8")

        # 1. env_probe.py
        run_cmd([sys.executable, str(SCRIPTS_DIR / "env_probe.py"), "--out", str(work_dir / "env.json")])
        assert (work_dir / "env.json").is_file()

        # 2. pdf_layout_parser.py on normal 3-page two-column PDF
        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "pdf_layout_parser.py"),
            "--pdf", str(pdf_path),
            "--out-dir", str(work_dir / "parse"),
        ])
        parsed = json.loads((work_dir / "parse" / "parsed_document.json").read_text(encoding="utf-8"))
        assert parsed["status"] in ("success", "partial"), parsed["status"]
        assert len(parsed["pages"]) == 3

        # Verify repeating headers & page numbers were separated out of body blocks
        hfs = parsed["document_structure"]["headers_footers"]
        assert len(hfs) >= 6, f"Expected >=6 header/footer blocks separated, got {len(hfs)}"
        body_text_all = "\n".join(b["text_normalized"] for b in parsed["blocks"])
        assert "Journal of Synthetic Science" not in body_text_all, "Running header leaked into body!"

        # Verify multi-column reading order restored LEFT_COL_FIRST before RIGHT_COL_FIRST
        idx_left = body_text_all.find("LEFT_COL_FIRST")
        idx_right = body_text_all.find("RIGHT_COL_FIRST")
        assert 0 <= idx_left < idx_right, f"Column reading order failed: left={idx_left}, right={idx_right}"

        # Verify academic structures detected
        assert parsed["document_structure"]["title"] is not None
        assert len(parsed["document_structure"]["sections"]) >= 3
        assert len(parsed["document_structure"]["equations"]) >= 1
        assert len(parsed["document_structure"]["figures"]) >= 1
        assert len(parsed["document_structure"]["references"]) >= 2

        # 3. table_reconstructor.py
        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "table_reconstructor.py"),
            "--pdf", str(pdf_path),
            "--parsed-doc", str(work_dir / "parse" / "parsed_document.json"),
            "--out-dir", str(work_dir / "parse"),
        ])
        tables_data = json.loads((work_dir / "parse" / "tables.json").read_text(encoding="utf-8"))
        assert tables_data["table_count"] >= 1, f"Expected >=1 table, got {tables_data}"
        assert "PIM-1-NH2" in tables_data["tables"][0]["markdown"]

        # 4. ocr_and_render.py (runs gracefully even if no render/OCR backend is installed)
        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "ocr_and_render.py"),
            "--pdf", str(pdf_path),
            "--audit", str(work_dir / "parse" / "quality_audit.json"),
            "--out-dir", str(work_dir / "parse"),
            "--no-ocr",
        ])
        assert (work_dir / "parse" / "ocr_and_renders.json").is_file()

        # 5. Encrypted PDF refusal test
        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "pdf_layout_parser.py"),
            "--pdf", str(enc_pdf_path),
            "--out-dir", str(work_dir / "enc_parse"),
        ], expect_rc=2)
        enc_parsed = json.loads((work_dir / "enc_parse" / "parsed_document.json").read_text(encoding="utf-8"))
        assert enc_parsed["status"] == "refused" and enc_parsed["error_code"] == "encrypted_pdf"

        # 6. Assemble result.json and run validate_contract.py
        result_obj = {
            "case_id": "self-test-reading-01",
            "status": "success",
            "title": parsed["document_structure"]["title"],
            "sections": parsed["document_structure"]["sections"],
            "tables": tables_data["tables"],
            "equations": parsed["document_structure"]["equations"],
            "references": parsed["document_structure"]["references"],
            "sources": [{"file": "synthetic_paper.pdf", "pages": 3, "backend": parsed["extraction_metadata"]["backend"]}],
            "uncertainty": [],
            "change_records": [{"action": "header_footer_separation", "count": len(hfs)}],
        }
        (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        run_cmd([
            sys.executable, str(SCRIPTS_DIR / "validate_contract.py"),
            "--result", str(out_dir / "result.json"),
            "--case", str(case_path),
            "--parsed-doc", str(work_dir / "parse" / "parsed_document.json"),
            "--out", str(work_dir / "validation.json"),
        ])
        val = json.loads((work_dir / "validation.json").read_text(encoding="utf-8"))
        assert val["passed"] is True and val["error_count"] == 0

    print("ALL READING-01 SELF-TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
