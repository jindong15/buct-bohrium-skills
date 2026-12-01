#!/usr/bin/env python3
"""
latex_toolkit.py (v2) — Unified, fail-fast, context-efficient LaTeX inspection,
multi-pass compilation, root-cause .log diagnosis, compiled-PDF quality audit,
PNG preview generation, and Harbor output_contract validator for Writing 13.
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

ERROR_HINTS: List[Tuple[str, str, str]] = [
    (r"File `([^`']+\.(?:sty|cls|def))' not found", "missing_package_or_cls", "Check with kpsewhich; replace with standard TeX Live package or document missing template class honestly."),
    (r"Undefined control sequence", "undefined_control_sequence", "Missing \\usepackage (e.g. amsmath for \\text/\\eqref, booktabs for \\toprule, graphicx for \\includegraphics) or typo in macro."),
    (r"Missing \$ inserted|Display math should end with \$\$", "math_mode_mismatch", "Unescaped '_' or '^' in text mode (escape as '\\_' or wrap formula in $...$)."),
    (r"Extra alignment tab has been changed to \\cr", "table_column_mismatch", "Row has more '&' separators than declared column spec in \\begin{tabular}{...}."),
    (r"Runaway argument|Paragraph ended before .* was complete", "unclosed_brace_or_arg", "Check for missing closing '}' or mismatched \\begin{...}/\\end{...}."),
    (r"Font .* not loadable|Package fontspec Error|Cannot find font", "missing_font", "Run 'fc-list :lang=zh' / 'fc-list' and select an actually installed system font."),
    (r"Package inputenc Error|Unicode character .* not set up for use with LaTeX", "unicode_in_pdflatex", "Switch compilation engine to xelatex (or lualatex) for UTF-8 / CJK / Unicode symbols."),
    (r"LaTeX Error: Environment (\S+) undefined", "undefined_environment", "Load the required package providing that environment (e.g. amsmath, tabularx, algorithm2e, subcaption)."),
]


def _cmd_ver(cmd: str) -> Optional[str]:
    p = shutil.which(cmd)
    if not p:
        return None
    try:
        proc = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=6, check=False)
        for ln in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
            if ln.strip():
                return ln.strip()[:140]
    except Exception:
        pass
    return "installed"


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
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
        elif isinstance(oc.get("fields"), list):
            for it in oc["fields"]:
                if isinstance(it, str):
                    keys.add(it)
                elif isinstance(it, dict) and isinstance(it.get("name"), str):
                    keys.add(it["name"])
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return sorted(keys)


def _strip_comments(src: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in src.splitlines())


def _expand_tex_tree(tex_path: Path) -> Tuple[str, List[Path]]:
    """Collect main tex and all existing \\input/\\include files."""
    seen: Set[Path] = set()
    ordered: List[Path] = []
    chunks: List[str] = []

    def walk(p: Path) -> None:
        rp = p.resolve()
        if rp in seen or not rp.is_file():
            return
        seen.add(rp)
        ordered.append(rp)
        clean = _strip_comments(rp.read_text(encoding="utf-8", errors="replace"))
        chunks.append(clean)
        for inc in re.findall(r"\\(?:input|include)\{([^}]+)\}", clean):
            cand = tex_path.parent / (inc if inc.endswith(".tex") else f"{inc}.tex")
            if not cand.is_file():
                cand = p.parent / (inc if inc.endswith(".tex") else f"{inc}.tex")
            if cand.is_file():
                walk(cand)

    walk(tex_path)
    return "\n".join(chunks), ordered


def run_inspect(input_dir: Path, out_path: Path) -> Dict[str, Any]:
    tools = ["xelatex", "pdflatex", "lualatex", "latexmk", "bibtex", "biber", "kpsewhich", "fc-list", "pdftoppm"]
    caps = {t: {"available": shutil.which(t) is not None, "version": _cmd_ver(t)} for t in tools}

    files = sorted(p for p in input_dir.rglob("*") if p.is_file()) if input_dir.is_dir() else []
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}

    tex_files = [p for p in files if p.suffix.lower() == ".tex"]
    bib_files = [p for p in files if p.suffix.lower() == ".bib"]
    cls_sty = [p for p in files if p.suffix.lower() in (".cls", ".sty")]
    entry_candidates: List[str] = []
    cjk_detected = False

    for tp in tex_files:
        txt = tp.read_text(encoding="utf-8", errors="replace")
        rel = str(tp.relative_to(input_dir))
        if "\\documentclass" in txt and "\\begin{document}" in txt:
            entry_candidates.append(rel)
        if CJK_RE.search(txt) or re.search(r"ctex|xeCJK|fontspec", txt):
            cjk_detected = True

    for p in files:
        if p.suffix.lower() in (".md", ".txt", ".json") and p.name.lower() != "case.json":
            if CJK_RE.search(p.read_text(encoding="utf-8", errors="replace")[:4000]):
                cjk_detected = True

    rec_engine = "xelatex" if (cjk_detected and caps["xelatex"]["available"]) else (
        "pdflatex" if caps["pdflatex"]["available"] else (
            "xelatex" if caps["xelatex"]["available"] else (
                "lualatex" if caps["lualatex"]["available"] else "unavailable"
            )
        )
    )

    rep = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys": _extract_contract_keys(case_data),
        "input_files": [str(p.relative_to(input_dir)) for p in files[:60]],
        "entry_tex_candidates": entry_candidates,
        "all_tex_files": [str(p.relative_to(input_dir)) for p in tex_files],
        "bib_files": [str(p.relative_to(input_dir)) for p in bib_files],
        "local_cls_sty": [str(p.relative_to(input_dir)) for p in cls_sty],
        "cjk_or_unicode_detected": cjk_detected,
        "recommended_engine": rec_engine,
        "tools": caps,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def parse_latex_log(log_text: str) -> Dict[str, Any]:
    fatal_errors: List[Dict[str, Any]] = []
    undef_refs: List[str] = []
    undef_cites: List[str] = []
    overfull: List[Dict[str, Any]] = []
    missing_pkgs: List[str] = []

    def classify(msg: str) -> Tuple[str, str]:
        for pat, kind, hint in ERROR_HINTS:
            if re.search(pat, msg):
                return kind, hint
        return "latex_error", "Inspect the cited file and line number in .tex and verify balanced braces/macros."

    for ln in log_text.splitlines():
        s = ln.strip()
        m_fle = re.match(r"^(.+?\.tex):(\d+):\s*(.+)$", s)
        if m_fle:
            msg = m_fle.group(3)
            kind, hint = classify(msg)
            fatal_errors.append({"file": m_fle.group(1), "line": int(m_fle.group(2)), "category": kind, "message": msg, "fix_hint": hint})
        elif s.startswith("! "):
            msg = s[2:]
            kind, hint = classify(msg)
            if not any(e["message"] == msg for e in fatal_errors[-3:]):
                fatal_errors.append({"file": None, "line": None, "category": kind, "message": msg, "fix_hint": hint})

        m_pkg = re.search(r"File `([^`']+\.(?:sty|cls|def))' not found", s)
        if m_pkg:
            missing_pkgs.append(m_pkg.group(1))
        m_ref = re.search(r"Reference `([^`']+)' on page \S+ undefined", s)
        if m_ref:
            undef_refs.append(m_ref.group(1))
        m_cite = re.search(r"Citation `([^`']+)' on page \S+ undefined", s)
        if m_cite:
            undef_cites.append(m_cite.group(1))
        m_ov = re.match(r"Overfull \\(hbox|vbox) \(([0-9.]+)pt too (wide|high)\)(.*)", s)
        if m_ov:
            pt = float(m_ov.group(2))
            if pt >= 4.0:
                overfull.append({"box": m_ov.group(1), "overflow_pt": pt, "detail": s[:140]})

    return {
        "fatal_errors": fatal_errors[:25],
        "missing_packages_or_cls": sorted(set(missing_pkgs)),
        "undefined_references": sorted(set(undef_refs)),
        "undefined_citations": sorted(set(undef_cites)),
        "overfull_boxes_ge_4pt": overfull[:25],
    }


def _audit_and_render_pdf(pdf_path: Path, preview_dir: Optional[Path], max_pages: int = 12) -> Dict[str, Any]:
    if not pdf_path.is_file():
        return {"exists": False, "page_count": 0, "blank_pages": [], "unresolved_markers": [], "rendered_previews": []}

    page_count = 0
    blank_pages: List[int] = []
    unresolved: List[Dict[str, Any]] = []
    previews: List[str] = []

    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(pdf_path))
        page_count = len(doc)
        if preview_dir:
            preview_dir.mkdir(parents=True, exist_ok=True)
        for i in range(page_count):
            txt = doc[i].get_text("text") or ""
            if len(txt.strip()) < 10 and len(doc[i].get_images()) == 0:
                blank_pages.append(i + 1)
            for m in re.finditer(r"(?:\?\?|\[[?]\])", txt):
                ctx = txt[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")
                unresolved.append({"page": i + 1, "marker": m.group(0), "context": ctx})
            if preview_dir and i < max_pages:
                out_p = preview_dir / f"page_{i+1:03d}.png"
                doc[i].get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), alpha=False).save(str(out_p))
                previews.append(str(out_p))
        doc.close()
    elif preview_dir and shutil.which("pdftoppm"):
        preview_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run([shutil.which("pdftoppm"), "-png", "-r", "150", "-l", str(max_pages), str(pdf_path), str(preview_dir / "page")], capture_output=True, timeout=60, check=False)  # type: ignore
        previews = sorted(str(p) for p in preview_dir.glob("page*.png"))
        page_count = len(previews)

    return {
        "exists": True,
        "pdf_bytes": pdf_path.stat().st_size,
        "page_count": page_count,
        "blank_pages": blank_pages,
        "unresolved_markers": unresolved[:20],
        "rendered_previews": previews,
    }


def run_build(tex_path: Path, engine: str, preview_dir: Optional[Path], out_path: Path) -> Dict[str, Any]:
    if not tex_path.is_file():
        rep = {"compile_succeeded": False, "error": f".tex file not found: {tex_path}"}
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return rep

    combined_src, _ = _expand_tex_tree(tex_path)
    work_dir = tex_path.parent
    stem = tex_path.stem

    if engine == "auto":
        needs_xe = bool(CJK_RE.search(combined_src) or re.search(r"ctex|xeCJK|fontspec", combined_src))
        engine = "xelatex" if (needs_xe and shutil.which("xelatex")) else (
            "pdflatex" if shutil.which("pdflatex") else ("xelatex" if shutil.which("xelatex") else "lualatex")
        )

    eng_bin = shutil.which(engine)
    if not eng_bin:
        rep = {"compile_succeeded": False, "engine": engine, "error": f"TeX engine '{engine}' not available on PATH."}
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return rep

    uses_biblatex = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{biblatex\}|\\addbibresource", combined_src))
    uses_bibtex = bool(re.search(r"\\bibliography\{", combined_src))
    passes: List[Dict[str, Any]] = []

    def exec_pass(cmd: List[str], label: str) -> int:
        proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=False)
        passes.append({"step": label, "command": " ".join(cmd), "returncode": proc.returncode})
        return proc.returncode

    tex_cmd = [eng_bin, "-interaction=nonstopmode", "-file-line-error", tex_path.name]
    log_path = work_dir / f"{stem}.log"
    pdf_path = work_dir / f"{stem}.pdf"

    # Pass 1 (fail-fast if fatal error prevents PDF/AUX generation!)
    rc1 = exec_pass(tex_cmd, "pass_1")
    diag1 = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
    fatal_stop = (rc1 != 0 and not pdf_path.is_file())

    rc_final = rc1
    if not fatal_stop:
        if uses_biblatex and shutil.which("biber"):
            exec_pass([shutil.which("biber"), stem], "biber")  # type: ignore
        elif uses_bibtex and shutil.which("bibtex"):
            exec_pass([shutil.which("bibtex"), stem], "bibtex")  # type: ignore
        rc2 = exec_pass(tex_cmd, "pass_2")
        diag2 = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
        # Run Pass 3 only if bib was used or refs/cites still settling
        if uses_bibtex or uses_biblatex or diag2.get("undefined_references") or diag2.get("undefined_citations"):
            rc_final = exec_pass(tex_cmd, "pass_3")
        else:
            rc_final = rc2

    log_diag = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else diag1
    pdf_audit = _audit_and_render_pdf(pdf_path, preview_dir)

    compile_ok = (rc_final == 0 and pdf_audit["exists"] and len(log_diag.get("fatal_errors") or []) == 0)
    rep = {
        "compile_succeeded": compile_ok,
        "stopped_early_on_pass1_error": fatal_stop,
        "engine": engine,
        "engine_version": _cmd_ver(engine),
        "passes": passes,
        "pdf_path": str(pdf_path) if pdf_audit["exists"] else None,
        "log_diagnostics": log_diag,
        "pdf_audit": pdf_audit,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def run_validate(tex_path: Path, build_report_path: Optional[Path], result_path: Path, case_path: Optional[Path], out_path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not tex_path.is_file():
        errors.append(f"Deliverable .tex file missing: {tex_path}")
    else:
        clean = _strip_comments(tex_path.read_text(encoding="utf-8", errors="replace"))
        # Balanced env check (only fatal syntax errors)
        stack: List[Tuple[str, int]] = []
        for lno, ln in enumerate(clean.splitlines(), start=1):
            for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", ln):
                k, env = m.group(1), m.group(2).strip()
                if k == "begin":
                    stack.append((env, lno))
                elif not stack or stack[-1][0] != env:
                    errors.append(f"Line {lno}: mismatched \\end{{{env}}}")
                else:
                    stack.pop()
        for env, lno in stack:
            errors.append(f"Line {lno}: unclosed \\begin{{{env}}}")
        if "\\resizebox" in clean:
            warnings.append("Found \\resizebox scaling hack; prefer tabularx/p{} columns when possible.")

    if build_report_path and build_report_path.is_file():
        br = json.loads(build_report_path.read_text(encoding="utf-8"))
        if not br.get("compile_succeeded"):
            warnings.append("Build report indicates compilation did not succeed cleanly; verify status='partial' and document root cause in uncertainty.")
        if (br.get("log_diagnostics") or {}).get("undefined_references"):
            warnings.append(f"Undefined references remain: {br['log_diagnostics']['undefined_references']}")
        if (br.get("log_diagnostics") or {}).get("undefined_citations"):
            warnings.append(f"Undefined citations remain: {br['log_diagnostics']['undefined_citations']}")
        if (br.get("pdf_audit") or {}).get("unresolved_markers"):
            warnings.append("Compiled PDF contains literal '??' or '[?]' markers.")

    contract_keys: List[str] = []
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
        missing_c = [k for k in contract_keys if k not in res]
        if missing_c:
            errors.append(f"result.json missing output_contract fields: {missing_c}")
        for req in ("status", "sources", "uncertainty"):
            if req not in res:
                errors.append(f"result.json missing required Harbor field '{req}'")
        if "build_environment" not in res:
            warnings.append("Recommended 'build_environment' (engine, version, passes, packages) missing in result.json")

    rep = {
        "passed": len(errors) == 0,
        "checked_contract_keys": contract_keys,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Adaptive LaTeX inspection, converged build, PDF audit & validation.")
    parser.add_argument("--mode", required=True, choices=["inspect", "build", "validate"])
    parser.add_argument("--input-dir", default=".")
    parser.add_argument("--tex", default=None)
    parser.add_argument("--engine", default="auto", choices=["auto", "pdflatex", "xelatex", "lualatex"])
    parser.add_argument("--preview-dir", default=None)
    parser.add_argument("--build-report", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "inspect":
        print(json.dumps(run_inspect(Path(args.input_dir), Path(args.out)), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "build":
        rep = run_build(Path(args.tex), args.engine, Path(args.preview_dir) if args.preview_dir else None, Path(args.out))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["compile_succeeded"] else 1
    rep = run_validate(
        Path(args.tex),
        Path(args.build_report) if args.build_report else None,
        Path(args.result),
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
