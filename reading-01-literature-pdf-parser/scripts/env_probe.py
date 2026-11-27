#!/usr/bin/env python3
"""
env_probe.py — Probe Harbor / local runtime capabilities for scientific PDF parsing.

Reads environment/resources.yaml (when present) and checks installed Python libraries
and CLI utilities (PyMuPDF, pdfplumber, pypdf, pdfminer, pdftotext, pdfinfo, pdftoppm,
pdfimages, tesseract, Pillow). Outputs a deterministic JSON capability manifest so the
parsing workflow chooses the highest-fidelity available backend without trial-and-error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


PYTHON_MODULES = [
    "fitz",          # PyMuPDF (preferred for layout/bbox/spans/render)
    "pdfplumber",    # Preferred for ruled & stream complex tables
    "pypdf",         # Lightweight PDF text/metadata/encryption inspection
    "pypdf2",        # Legacy fallback
    "pdfminer",      # pdfminer.six fine-grained layout fallback
    "PIL",           # Pillow image preprocessing for OCR/cropping
    "pytesseract",   # Python wrapper for Tesseract OCR
    "cv2",           # OpenCV optional image deskew/binarization
    "numpy",         # Array ops for projection-profile column detection
    "yaml",          # PyYAML for reading environment/resources.yaml
]

CLI_TOOLS = [
    "pdftotext",
    "pdfinfo",
    "pdftoppm",
    "pdfimages",
    "qpdf",
    "mutool",
    "tesseract",
    "gs",
    "fc-list",
]


def _get_cmd_version(cmd: str) -> Optional[str]:
    path = shutil.which(cmd)
    if not path:
        return None
    for flag in ("--version", "-v", "-V"):
        try:
            proc = subprocess.run(
                [path, flag],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
            first_line = next(
                (ln.strip() for ln in combined.splitlines() if ln.strip()),
                None,
            )
            if first_line:
                return first_line[:200]
        except Exception:
            continue
    return "installed (version flag unavailable)"


def _get_tesseract_langs(tesseract_path: Optional[str]) -> List[str]:
    if not tesseract_path:
        return []
    try:
        proc = subprocess.run(
            [tesseract_path, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
        return [ln for ln in lines if not ln.lower().startswith("list of available")]
    except Exception:
        return []


def _parse_resources_yaml(paths: List[Path]) -> Dict[str, Any]:
    for p in paths:
        if p.is_file():
            raw = p.read_text(encoding="utf-8", errors="replace")
            result: Dict[str, Any] = {"found": True, "path": str(p)}
            if importlib.util.find_spec("yaml") is not None:
                import yaml  # type: ignore
                try:
                    result["parsed"] = yaml.safe_load(raw)
                    return result
                except Exception as exc:
                    result["parse_warning"] = f"YAML parse error: {exc}"
            result["raw_excerpt"] = raw[:4000]
            return result
    return {"found": False, "searched": [str(p) for p in paths]}


def probe_environment(resources_yaml: Optional[str] = None) -> Dict[str, Any]:
    py_caps: Dict[str, Dict[str, Any]] = {}
    for mod in PYTHON_MODULES:
        spec = importlib.util.find_spec(mod)
        version = None
        if spec is not None:
            try:
                imported = __import__(mod)
                version = getattr(imported, "__version__", None) or getattr(imported, "VERSION", None)
                if version is not None:
                    version = str(version)
            except Exception as exc:
                version = f"import_error: {exc}"
        py_caps[mod] = {"available": spec is not None, "version": version}

    cli_caps: Dict[str, Dict[str, Any]] = {}
    for tool in CLI_TOOLS:
        path = shutil.which(tool)
        cli_caps[tool] = {
            "available": path is not None,
            "path": path,
            "version": _get_cmd_version(tool) if path else None,
        }

    tesseract_langs = _get_tesseract_langs(cli_caps["tesseract"]["path"])

    candidate_yaml_paths = []
    if resources_yaml:
        candidate_yaml_paths.append(Path(resources_yaml))
    candidate_yaml_paths.extend([
        Path("/environment/resources.yaml"),
        Path("environment/resources.yaml"),
        Path("/app/environment/resources.yaml"),
    ])

    # Determine recommended backend cascade
    if py_caps["fitz"]["available"]:
        layout_backend = "fitz"
    elif py_caps["pdfplumber"]["available"]:
        layout_backend = "pdfplumber"
    elif cli_caps["pdftotext"]["available"]:
        layout_backend = "pdftotext_bbox"
    elif py_caps["pypdf"]["available"]:
        layout_backend = "pypdf"
    else:
        layout_backend = "raw_pdf_fallback"

    if py_caps["pdfplumber"]["available"]:
        table_backend = "pdfplumber+fitz" if py_caps["fitz"]["available"] else "pdfplumber"
    elif py_caps["fitz"]["available"]:
        table_backend = "fitz"
    else:
        table_backend = "text_alignment_heuristic"

    if py_caps["fitz"]["available"]:
        render_backend = "fitz"
    elif cli_caps["pdftoppm"]["available"]:
        render_backend = "pdftoppm"
    else:
        render_backend = "unavailable"

    ocr_backend = "tesseract" if cli_caps["tesseract"]["available"] else "unavailable"

    return {
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "cwd": os.getcwd(),
        "python_modules": py_caps,
        "cli_tools": cli_caps,
        "tesseract_languages": tesseract_langs,
        "resources_yaml": _parse_resources_yaml(candidate_yaml_paths),
        "recommended_backends": {
            "layout_text": layout_backend,
            "tables": table_backend,
            "render": render_backend,
            "ocr": ocr_backend,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe runtime capabilities for PDF parsing.")
    parser.add_argument("--resources-yaml", default=None, help="Optional path to environment/resources.yaml")
    parser.add_argument("--out", default=None, help="Optional JSON output path")
    args = parser.parse_args()

    manifest = probe_environment(args.resources_yaml)
    payload = json.dumps(manifest, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
