#!/usr/bin/env python3
"""
latex_build_and_audit.py — TeX toolchain probe, static .tex/.bib linter,
converged multi-pass LaTeX compiler with root-cause log parser, PDF->PNG
visual preview renderer, and Harbor output_contract validator for
Writing 13 (LaTeX Writing & Compilation).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _cmd_ver(cmd: str) -> Optional[str]:
    p = shutil.which(cmd)
    if not p:
        return None
    try:
        proc = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=6, check=False)
        for ln in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
            if ln.strip():
                return ln.strip()[:160]
    except Exception:
        pass
    return "installed"


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        if isinstance(oc.get("properties"), dict):
            keys.update(oc["properties"].keys())
        if isinstance(oc.get("fields"), dict):
            keys.update(oc["fields"].keys())
    return keys


def _strip_tex_comments(src: str) -> str:
    out_lines = []
    for ln in src.splitlines():
        out_lines.append(re.sub(r"(?<!\\)%.*$", "", ln))
    return "\n".join(out_lines)


def run_probe(project_dir: Path, out_path: Path) -> Dict[str, Any]:
    tools = ["xelatex", "pdflatex", "lualatex", "latexmk", "bibtex", "biber", "kpsewhich", "fc-list", "pdftoppm"]
    caps = {t: {"available": shutil.which(t) is not None, "path": shutil.which(t), "version": _cmd_ver(t)} for t in tools}

    tex_files = sorted(str(p.relative_to(project_dir)) for p in project_dir.rglob("*.tex")) if project_dir.is_dir() else []
    bib_files = sorted(str(p.relative_to(project_dir)) for p in project_dir.rglob("*.bib")) if project_dir.is_dir() else []
    cls_sty = sorted(str(p.relative_to(project_dir)) for p in project_dir.rglob("*") if p.suffix.lower() in (".cls", ".sty")) if project_dir.is_dir() else []

    needs_xelatex = False
    for rel in tex_files:
        txt = (project_dir / rel).read_text(encoding="utf-8", errors="replace")
        if CJK_RE.search(txt) or re.search(r"\\usepackage(?:\[[^\]]*\])?\{(?:ctex|xeCJK|fontspec)\}|\\documentclass(?:\[[^\]]*\])?\{ctex", txt):
            needs_xelatex = True

    rec_engine = "xelatex" if (needs_xelatex and caps["xelatex"]["available"]) else (
        "pdflatex" if caps["pdflatex"]["available"] else (
            "xelatex" if caps["xelatex"]["available"] else (
                "lualatex" if caps["lualatex"]["available"] else "unavailable"
            )
        )
    )

    rep = {
        "tools": caps,
        "tex_files": tex_files,
        "bib_files": bib_files,
        "local_cls_sty": cls_sty,
        "cjk_or_unicode_detected": needs_xelatex,
        "recommended_engine": rec_engine,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def run_lint(tex_path: Path, out_path: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not tex_path.is_file():
        return {"passed": False, "errors": [f".tex file not found: {tex_path}"], "warnings": []}

    raw = tex_path.read_text(encoding="utf-8", errors="replace")
    clean = _strip_tex_comments(raw)
    base_dir = tex_path.parent

    # Inline \input{} / \include{} files for cross-file label/cite checks
    combined = clean
    for inc in re.findall(r"\\(?:input|include)\{([^}]+)\}", clean):
        cand = base_dir / (inc if inc.endswith(".tex") else f"{inc}.tex")
        if cand.is_file():
            combined += "\n" + _strip_tex_comments(cand.read_text(encoding="utf-8", errors="replace"))
        else:
            errors.append(f"Missing included file referenced by \\input/\\include: '{inc}'")

    # 1. Balanced \begin{env} ... \end{env} stack check
    stack: List[Tuple[str, int]] = []
    for lno, ln in enumerate(clean.splitlines(), start=1):
        for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", ln):
            kind, env = m.group(1), m.group(2).strip()
            if kind == "begin":
                stack.append((env, lno))
            else:
                if not stack:
                    errors.append(f"Line {lno}: unexpected \\end{{{env}}} without matching \\begin")
                elif stack[-1][0] != env:
                    errors.append(f"Line {lno}: mismatched \\end{{{env}}} (expected \\end{{{stack[-1][0]}}} opened at line {stack[-1][1]})")
                else:
                    stack.pop()
    for env, lno in stack:
        errors.append(f"Line {lno}: unclosed \\begin{{{env}}}")

    # 2. Label <-> Ref cross-check
    labels = set(re.findall(r"\\label\{([^}]+)\}", combined))
    refs = set(re.findall(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]+)\}", combined))
    undef_refs = sorted(r for r in refs if r not in labels)
    if undef_refs:
        errors.append(f"Undefined \\ref/\\eqref label(s): {undef_refs}")

    # 3. Cite <-> .bib cross-check
    cites: Set[str] = set()
    for grp in re.findall(r"\\cite[a-zA-Z*]*?(?:\[[^\]]*\])*\{([^}]+)\}", combined):
        for k in grp.split(","):
            if k.strip():
                cites.add(k.strip())
    bib_keys: Set[str] = set()
    bib_refs = re.findall(r"\\bibliography\{([^}]+)\}|\\addbibresource\{([^}]+)\}", combined)
    found_bib_files = []
    for b1, b2 in bib_refs:
        for item in (b1 or b2).split(","):
            bn = item.strip()
            if not bn:
                continue
            cand = base_dir / (bn if bn.endswith(".bib") else f"{bn}.bib")
            if cand.is_file():
                found_bib_files.append(cand)
                btxt = cand.read_text(encoding="utf-8", errors="replace")
                bib_keys.update(m.group(1).strip() for m in re.finditer(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", btxt))
            else:
                errors.append(f"Missing bibliography file referenced in .tex: '{bn}'")
    # Also scan \bibitem keys if inline thebibliography is used
    bib_keys.update(re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", combined))
    if cites and (found_bib_files or "\\begin{thebibliography}" in combined):
        undef_cites = sorted(c for c in cites if c not in bib_keys)
        if undef_cites:
            errors.append(f"Undefined \\cite key(s) absent from .bib/thebibliography: {undef_cites}")

    # 4. Package hygiene checks
    pkgs = [p.strip() for grp in re.findall(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}", clean) for p in grp.split(",")]
    if "hyperref" in pkgs:
        hi = pkgs.index("hyperref")
        after_h = [p for p in pkgs[hi + 1:] if p not in ("cleveref", "glossaries", "bookmark", "algorithm")]
        if after_h:
            warnings.append(f"Package load-order risk: 'hyperref' loaded before {after_h}; normally load hyperref last (before cleveref).")
    if ("\\toprule" in combined or "\\midrule" in combined) and "booktabs" not in pkgs:
        errors.append("Uses \\toprule/\\midrule without loading \\usepackage{booktabs}.")
    if "\\resizebox" in combined:
        warnings.append("Detected \\resizebox scaling hack; prefer tabularx/p{} columns or adjusted column spacing for legible typography.")

    rep = {
        "passed": len(errors) == 0,
        "tex_file": str(tex_path),
        "packages": pkgs,
        "labels_count": len(labels),
        "refs_count": len(refs),
        "cites_count": len(cites),
        "bib_keys_count": len(bib_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def parse_latex_log(log_text: str) -> Dict[str, Any]:
    fatal_errors: List[Dict[str, Any]] = []
    undef_refs: List[str] = []
    undef_cites: List[str] = []
    overfull: List[str] = []
    missing_pkgs: List[str] = []

    for ln in log_text.splitlines():
        s = ln.strip()
        # file-line-error style: ./main.tex:42: Undefined control sequence.
        m_fle = re.match(r"^(.+?\.tex):(\d+):\s*(.+)$", s)
        if m_fle:
            fatal_errors.append({"file": m_fle.group(1), "line": int(m_fle.group(2)), "message": m_fle.group(3)})
        elif s.startswith("! "):
            fatal_errors.append({"file": None, "line": None, "message": s[2:]})

        m_pkg = re.search(r"File `([^`']+\.(?:sty|cls|def))' not found", s)
        if m_pkg:
            missing_pkgs.append(m_pkg.group(1))
        m_ref = re.search(r"Reference `([^`']+)' on page \S+ undefined", s)
        if m_ref:
            undef_refs.append(m_ref.group(1))
        m_cite = re.search(r"Citation `([^`']+)' on page \S+ undefined", s)
        if m_cite:
            undef_cites.append(m_cite.group(1))
        if s.startswith("Overfull \\hbox") or s.startswith("Overfull \\vbox"):
            overfull.append(s[:160])

    return {
        "fatal_errors": fatal_errors[:40],
        "missing_packages_or_cls": sorted(set(missing_pkgs)),
        "undefined_references": sorted(set(undef_refs)),
        "undefined_citations": sorted(set(undef_cites)),
        "overfull_boxes": overfull[:40],
    }


def _render_pdf_previews(pdf_path: Path, preview_dir: Path, max_pages: int = 10) -> List[str]:
    rendered: List[str] = []
    if not pdf_path.is_file():
        return rendered
    preview_dir.mkdir(parents=True, exist_ok=True)
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        for i in range(min(len(doc), max_pages)):
            out_p = preview_dir / f"page_{i+1:03d}.png"
            doc[i].get_pixmap(matrix=fitz.Matrix(160 / 72, 160 / 72), alpha=False).save(str(out_p))
            rendered.append(str(out_p))
        doc.close()
        return rendered
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        subprocess.run([pdftoppm, "-png", "-r", "160", "-l", str(max_pages), str(pdf_path), str(preview_dir / "page")], capture_output=True, timeout=60, check=False)
        rendered = sorted(str(p) for p in preview_dir.glob("page*.png"))
    return rendered


def run_build(tex_path: Path, engine: str, preview_dir: Optional[Path], out_path: Path) -> Dict[str, Any]:
    raw = tex_path.read_text(encoding="utf-8", errors="replace")
    work_dir = tex_path.parent
    stem = tex_path.stem

    if engine == "auto":
        needs_xe = bool(CJK_RE.search(raw) or re.search(r"ctex|xeCJK|fontspec", raw))
        engine = "xelatex" if (needs_xe and shutil.which("xelatex")) else ("pdflatex" if shutil.which("pdflatex") else ("xelatex" if shutil.which("xelatex") else "lualatex"))

    eng_bin = shutil.which(engine)
    if not eng_bin:
        rep = {"compile_succeeded": False, "engine": engine, "error": f"TeX engine '{engine}' not found on PATH."}
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return rep

    uses_biblatex = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{biblatex\}|\\addbibresource", raw))
    uses_bibtex = bool(re.search(r"\\bibliography\{", raw))
    passes: List[Dict[str, Any]] = []

    def exec_pass(cmd: List[str], label: str) -> int:
        proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)
        passes.append({"step": label, "command": " ".join(cmd), "returncode": proc.returncode})
        return proc.returncode

    tex_cmd = [eng_bin, "-interaction=nonstopmode", "-file-line-error", tex_path.name]
    exec_pass(tex_cmd, "pass_1")
    if uses_biblatex and shutil.which("biber"):
        exec_pass([shutil.which("biber"), stem], "biber")  # type: ignore
    elif uses_bibtex and shutil.which("bibtex"):
        exec_pass([shutil.which("bibtex"), stem], "bibtex")  # type: ignore
    exec_pass(tex_cmd, "pass_2")
    rc_final = exec_pass(tex_cmd, "pass_3")

    log_path = work_dir / f"{stem}.log"
    pdf_path = work_dir / f"{stem}.pdf"
    log_diag = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
    previews = _render_pdf_previews(pdf_path, preview_dir) if (preview_dir and pdf_path.is_file()) else []

    rep = {
        "compile_succeeded": (rc_final == 0 and pdf_path.is_file() and len(log_diag.get("fatal_errors") or []) == 0),
        "engine": engine,
        "engine_version": _cmd_ver(engine),
        "passes": passes,
        "pdf_path": str(pdf_path) if pdf_path.is_file() else None,
        "pdf_bytes": pdf_path.stat().st_size if pdf_path.is_file() else 0,
        "log_diagnostics": log_diag,
        "rendered_previews": previews,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def run_validate(tex_path: Path, result_path: Path, case_path: Optional[Path], out_path: Path) -> Dict[str, Any]:
    lint = run_lint(tex_path)
    errors = list(lint["errors"])
    warnings = list(lint["warnings"])
    contract_keys: Set[str] = set()

    if not result_path.is_file():
        errors.append(f"result.json not found at {result_path}")
    else:
        res = json.loads(result_path.read_text(encoding="utf-8"))
        case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.is_file()) else {}
        exp_cid = case_data.get("case_id") or case_data.get("id")
        if not res.get("case_id"):
            errors.append("result.json missing 'case_id'")
        elif exp_cid and str(res["case_id"]) != str(exp_cid):
            errors.append(f"case_id mismatch: got '{res['case_id']}', expected '{exp_cid}'")
        contract_keys = _extract_contract_keys(case_data)
        missing_c = sorted(k for k in contract_keys if k not in res)
        if missing_c:
            errors.append(f"result.json missing output_contract fields: {missing_c}")
        for req in ("status", "sources", "uncertainty"):
            if req not in res:
                errors.append(f"result.json missing required Harbor field '{req}'")
        if "build_environment" not in res:
            warnings.append("Recommended 'build_environment' metadata (engine/version/passes) missing in result.json")

    rep = {
        "passed": len(errors) == 0,
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe, lint, compile, preview, and validate LaTeX projects.")
    parser.add_argument("--mode", required=True, choices=["probe", "lint", "build", "validate"])
    parser.add_argument("--project-dir", default=".")
    parser.add_argument("--tex", default=None)
    parser.add_argument("--engine", default="auto", choices=["auto", "pdflatex", "xelatex", "lualatex"])
    parser.add_argument("--preview-dir", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "probe":
        print(json.dumps(run_probe(Path(args.project_dir), Path(args.out)), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "lint":
        rep = run_lint(Path(args.tex), Path(args.out))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] else 1
    if args.mode == "build":
        rep = run_build(Path(args.tex), args.engine, Path(args.preview_dir) if args.preview_dir else None, Path(args.out))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["compile_succeeded"] else 1
    rep = run_validate(Path(args.tex), Path(args.result), Path(args.case) if args.case else None, Path(args.out))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
