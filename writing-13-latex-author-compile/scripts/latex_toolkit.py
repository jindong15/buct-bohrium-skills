#!/usr/bin/env python3
"""
latex_toolkit.py (v3) — Unified, fail-fast, zero-dependency LaTeX inspection
(static xref/bib/package-order/asset pre-audit + compact agent_digest.md),
multi-pass converged compilation with cascade-deduplicated .log & .blg diagnosis,
compiled-PDF quality audit (PyMuPDF or Poppler fallback), PNG preview generation,
unified-diff provenance generation, and Harbor output_contract validation.
"""

from __future__ import annotations

import argparse
import difflib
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
    (r"Too many \}'s", "too_many_closing_braces", "Extra closing '}' or mismatched group/environment braces earlier in the file."),
    (r"Missing \\begin\{document\}", "missing_begin_document", "Stray text, unescaped character, or broken macro in the preamble before \\begin{document}."),
    (r"Option clash for package (\S+)", "option_clash", "Package was loaded twice with conflicting options (e.g. via documentclass or another package); pass options via \\PassOptionsToPackage before loading."),
    (r"Command \\\S+ already defined", "already_defined", "Conflicting packages define the same macro; reorder packages or remove the redundant package."),
    (r"Font .* not loadable|Package fontspec Error|Cannot find font", "missing_font", "Run 'fc-list :lang=zh' / 'fc-list' and select an actually installed system font."),
    (r"Package inputenc Error|Unicode character .* not set up for use with LaTeX", "unicode_in_pdflatex", "Switch compilation engine to xelatex (or lualatex) for UTF-8 / CJK / Unicode symbols."),
    (r"LaTeX Error: Environment (\S+) undefined", "undefined_environment", "Load the required package providing that environment (e.g. amsmath, tabularx, longtable, subcaption)."),
    (r"Package natbib Error", "natbib_error", "Check \\bibliographystyle compatibility with natbib or conflicting biblatex import."),
    (r"Package biblatex Error", "biblatex_error", "Ensure biber backend matches compilation command and \\addbibresource points to an existing .bib file."),
    (r"Package siunitx Error", "siunitx_error", "Check S-column header wrapping ({Header}) or siunitx v2/v3 macro compatibility (\\SI vs \\qty)."),
    (r"Float too large for page", "float_too_large", "Reduce figure height or split large table across pages using longtable."),
    (r"Emergency stop", "emergency_stop", "Fatal compiler abort triggered by an earlier syntax/file error; fix the earliest preceding error first."),
]

TEX_EXTENSIONS = (".tex", ".bib", ".cls", ".sty")
IMAGE_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".eps")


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


def _kpsewhich_exists(filename: str) -> Optional[bool]:
    kp = shutil.which("kpsewhich")
    if not kp:
        return None
    try:
        proc = subprocess.run([kp, filename], capture_output=True, text=True, timeout=5, check=False)
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except Exception:
        return None


def _parse_bib_keys(bib_files: List[Path]) -> Set[str]:
    keys: Set[str] = set()
    for bf in bib_files:
        txt = bf.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"@([A-Za-z]+)\s*[\{\(]\s*([^,\s\}\)]+)\s*,", txt):
            etype = m.group(1).lower()
            if etype not in ("string", "preamble", "comment"):
                keys.add(m.group(2).strip())
    return keys


def _strip_math_and_safe_macros(line: str) -> str:
    """Mask math segments and macro arguments where '_' or '%' are expected."""
    out = re.sub(r"\$\$[^$]*\$\$|\$[^$]*\$|\\\([^)]*\\\)|\\\[[^\]]*\\\]", " MATH ", line)
    out = re.sub(
        r"\\(?:url|href|path|texttt|label|ref|eqref|autoref|cref|Cref|pageref|cite[a-zA-Z]*|parencite|textcite|autocite|includegraphics|input|include|bibliography|addbibresource|usepackage|documentclass)(?:\[[^\]]*\])?\{[^}]*\}",
        " MACRO ",
        out,
    )
    return out


def _static_audit(input_dir: Path, entry_files: List[Path], bib_files: List[Path], cls_sty_files: List[Path], caps: Dict[str, Any], cjk_detected: bool) -> Dict[str, Any]:
    local_cls_sty_names = {p.name for p in cls_sty_files}
    combined_chunks: List[str] = []
    all_included_paths: List[Path] = []
    missing_assets: List[Dict[str, str]] = []
    entry_dir = entry_files[0].parent if entry_files else input_dir

    if entry_files:
        combined_src, all_included_paths = _expand_tex_tree(entry_files[0])
        combined_chunks.append(combined_src)
    else:
        for tp in sorted(input_dir.rglob("*.tex")) if input_dir.is_dir() else []:
            combined_chunks.append(_strip_comments(tp.read_text(encoding="utf-8", errors="replace")))
            all_included_paths.append(tp)

    src = "\n".join(combined_chunks)

    # 1. Classes & packages + availability
    doc_classes = [m.strip() for m in re.findall(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", src)]
    pkg_order: List[str] = []
    pkg_opts: List[Tuple[str, str]] = []
    for opt, raw in re.findall(r"\\usepackage(?:\[([^\]]*)\])?\{([^}]+)\}", src):
        for pkg in raw.split(","):
            name = pkg.strip()
            if name:
                pkg_order.append(name)
                pkg_opts.append((name, opt or ""))

    missing_pkgs: List[str] = []
    if caps.get("kpsewhich", {}).get("available"):
        for cls_name in doc_classes:
            fn = cls_name if cls_name.endswith(".cls") else f"{cls_name}.cls"
            if fn not in local_cls_sty_names and _kpsewhich_exists(fn) is False:
                missing_pkgs.append(fn)
        seen_p: Set[str] = set()
        for pkg in pkg_order:
            if pkg in seen_p:
                continue
            seen_p.add(pkg)
            fn = pkg if pkg.endswith(".sty") else f"{pkg}.sty"
            if fn not in local_cls_sty_names and _kpsewhich_exists(fn) is False:
                missing_pkgs.append(fn)

    # 2. Package load-order & conflict hazards
    hazards: List[str] = []
    pkg_set = set(pkg_order)
    if "hyperref" in pkg_set:
        hi = pkg_order.index("hyperref")
        for should_precede in ("amsmath", "amsthm", "geometry", "natbib", "graphicx"):
            if should_precede in pkg_set and pkg_order.index(should_precede) > hi:
                hazards.append(f"hyperref loaded before {should_precede}; load {should_precede} before hyperref.")
        if "cleveref" in pkg_set and pkg_order.index("cleveref") < hi:
            hazards.append("cleveref loaded before hyperref; load cleveref AFTER hyperref.")
    if "subfig" in pkg_set and "subcaption" in pkg_set:
        hazards.append("Both subfig and subcaption are loaded; they conflict—keep only subcaption.")
    if ("ctex" in pkg_set or "xeCJK" in pkg_set or "fontspec" in pkg_set) and not (
        caps.get("xelatex", {}).get("available") or caps.get("lualatex", {}).get("available")
    ):
        hazards.append("ctex/xeCJK/fontspec detected but neither xelatex nor lualatex is available.")
    if any(p == "inputenc" and "utf8" in opt.lower() for p, opt in pkg_opts) and (
        cjk_detected or bool(pkg_set & {"ctex", "xeCJK", "fontspec"})
    ):
        hazards.append("inputenc[utf8] conflicts with xelatex/lualatex CJK/fontspec pipelines; drop inputenc under XeLaTeX.")

    # 3. Cross-reference & citation graph
    label_counts: Dict[str, int] = {}
    for lbl in re.findall(r"\\label\{([^}]+)\}", src):
        k = lbl.strip()
        label_counts[k] = label_counts.get(k, 0) + 1
    duplicate_labels = sorted(k for k, v in label_counts.items() if v > 1)
    defined_labels = set(label_counts.keys())

    referenced_labels: List[str] = []
    for raw in re.findall(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]+)\}", src):
        for item in raw.split(","):
            s = item.strip()
            if s:
                referenced_labels.append(s)
    dangling_refs = sorted({r for r in referenced_labels if r not in defined_labels})

    cited_keys: List[str] = []
    for raw in re.findall(r"\\(?:cite[a-zA-Z]*|parencite|textcite|autocite)(?:\[[^\]]*\])*\{([^}]+)\}", src):
        for item in raw.split(","):
            s = item.strip()
            if s:
                cited_keys.append(s)
    bib_keys = _parse_bib_keys(bib_files)
    uses_external_bib = bool(bib_files or re.search(r"\\bibliography\{|\\addbibresource\{", src))
    missing_bib_keys = sorted({k for k in cited_keys if k not in bib_keys}) if uses_external_bib else []
    unused_bib_keys = sorted(bib_keys - set(cited_keys)) if bib_keys else []

    # 4. Referenced asset checks (\input, \bibliography, \includegraphics)
    for tp in all_included_paths:
        clean_tp = _strip_comments(tp.read_text(encoding="utf-8", errors="replace"))
        base = tp.parent
        for inc in re.findall(r"\\(?:input|include)\{([^}]+)\}", clean_tp):
            fn = inc if inc.endswith(".tex") else f"{inc}.tex"
            if not (base / fn).is_file() and not (entry_dir / fn).is_file():
                missing_assets.append({"kind": "tex_include", "target": inc, "from": tp.name})
        for raw_bib in re.findall(r"\\(?:bibliography|addbibresource)(?:\[[^\]]*\])?\{([^}]+)\}", clean_tp):
            for b in raw_bib.split(","):
                bs = b.strip()
                if not bs:
                    continue
                fn = bs if bs.endswith(".bib") else f"{bs}.bib"
                if not (base / fn).is_file() and not (entry_dir / fn).is_file() and not any(p.name == fn for p in bib_files):
                    missing_assets.append({"kind": "bib_resource", "target": bs, "from": tp.name})
        for img in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", clean_tp):
            ims = img.strip()
            candidates = [base / ims, entry_dir / ims]
            if Path(ims).suffix == "":
                for ext in IMAGE_EXTENSIONS:
                    candidates.extend([base / f"{ims}{ext}", entry_dir / f"{ims}{ext}"])
            if not any(c.is_file() for c in candidates):
                missing_assets.append({"kind": "figure", "target": ims, "from": tp.name})

    # 5. Template & typography pre-checks
    template_metadata = {
        "document_classes": doc_classes,
        "has_title": "\\title" in src,
        "has_author": "\\author" in src,
        "has_maketitle": "\\maketitle" in src,
        "has_abstract": "\\begin{abstract}" in src,
    }
    typography_warnings: List[str] = []
    if "\\resizebox" in src:
        typography_warnings.append("Found \\resizebox scaling; prefer tabularx/longtable/p{} columns.")
    if "$$" in src:
        typography_warnings.append("Found legacy display math '$$...$$'; prefer \\[...\\] or \\begin{equation}/\\begin{align}.")
    unescaped_lines: List[int] = []
    in_skip_env = False
    for idx, raw_ln in enumerate(src.splitlines(), start=1):
        if re.search(r"\\begin\{(?:equation|align|gather|multline|eqnarray|verbatim|lstlisting)\*?\}", raw_ln):
            in_skip_env = True
        if re.search(r"\\end\{(?:equation|align|gather|multline|eqnarray|verbatim|lstlisting)\*?\}", raw_ln):
            in_skip_env = False
            continue
        if in_skip_env:
            continue
        masked = _strip_math_and_safe_macros(raw_ln)
        if re.search(r"(?<!\\)_", masked):
            unescaped_lines.append(idx)
    if unescaped_lines:
        typography_warnings.append(f"Possible unescaped '_' in text mode at expanded lines: {unescaped_lines[:10]}")

    return {
        "missing_local_or_tex_packages": sorted(set(missing_pkgs)),
        "package_hazards": hazards,
        "xref_audit": {
            "defined_labels_count": len(defined_labels),
            "duplicate_labels": duplicate_labels,
            "dangling_refs": dangling_refs,
            "cited_keys_count": len(set(cited_keys)),
            "bib_keys_count": len(bib_keys),
            "missing_bib_keys": missing_bib_keys,
            "unused_bib_keys": unused_bib_keys[:25],
        },
        "missing_assets": missing_assets,
        "template_metadata": template_metadata,
        "typography_warnings": typography_warnings,
    }


def _write_agent_digest(rep: Dict[str, Any], digest_path: Path) -> None:
    sa = rep.get("static_audit", {})
    xref = sa.get("xref_audit", {})
    avail_tools = [k for k, v in (rep.get("tools") or {}).items() if v.get("available")]
    lines = [
        f"# LaTeX Inspect Digest (case_id: {rep.get('case_id')})",
        f"- Recommended engine: `{rep.get('recommended_engine')}` (CJK/Unicode: `{rep.get('cjk_or_unicode_detected')}`)",
        f"- Entry .tex candidates: `{rep.get('entry_tex_candidates')}`",
        f"- Required `output_contract` keys: `{rep.get('contract_keys')}`",
        f"- Available tools: `{', '.join(avail_tools)}`",
        f"- Local `.cls/.sty`: `{rep.get('local_cls_sty')}` | `.bib`: `{rep.get('bib_files')}`",
        "## Static Pre-Audit",
        f"- Missing TeX packages/classes: `{sa.get('missing_local_or_tex_packages')}`",
        f"- Package hazards: `{sa.get('package_hazards')}`",
        f"- Duplicate labels: `{xref.get('duplicate_labels')}` | Dangling refs: `{xref.get('dangling_refs')}`",
        f"- Missing bib keys: `{xref.get('missing_bib_keys')}` | Missing assets: `{sa.get('missing_assets')}`",
        f"- Typography warnings: `{sa.get('typography_warnings')}`",
    ]
    text = "\n".join(lines) + "\n"
    if len(text.encode("utf-8")) > 3000:
        text = text[:2950] + "\n...[truncated]\n"
    digest_path.parent.mkdir(parents=True, exist_ok=True)
    digest_path.write_text(text, encoding="utf-8")


def run_inspect(input_dir: Path, out_path: Path, digest_out: Optional[Path] = None) -> Dict[str, Any]:
    tools = ["xelatex", "pdflatex", "lualatex", "latexmk", "bibtex", "biber", "kpsewhich", "fc-list", "pdftoppm", "pdftotext", "pdfinfo"]
    caps = {t: {"available": shutil.which(t) is not None, "version": _cmd_ver(t)} for t in tools}

    files = sorted(p for p in input_dir.rglob("*") if p.is_file()) if input_dir.is_dir() else []
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}

    tex_files = [p for p in files if p.suffix.lower() == ".tex"]
    bib_files = [p for p in files if p.suffix.lower() == ".bib"]
    cls_sty = [p for p in files if p.suffix.lower() in (".cls", ".sty")]
    entry_paths: List[Path] = []
    entry_candidates: List[str] = []
    cjk_detected = False

    for tp in tex_files:
        txt = tp.read_text(encoding="utf-8", errors="replace")
        rel = str(tp.relative_to(input_dir))
        if "\\documentclass" in txt and "\\begin{document}" in txt:
            entry_candidates.append(rel)
            entry_paths.append(tp)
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

    static_audit = _static_audit(input_dir, entry_paths, bib_files, cls_sty, caps, cjk_detected)
    digest_path = digest_out or (out_path.parent / "agent_digest.md")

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
        "static_audit": static_audit,
        "agent_digest_path": str(digest_path),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_agent_digest(rep, digest_path)
    return rep


def parse_latex_log(log_text: str) -> Dict[str, Any]:
    fatal_errors: List[Dict[str, Any]] = []
    undef_refs: List[str] = []
    undef_cites: List[str] = []
    mult_labels: List[str] = []
    overfull: List[Dict[str, Any]] = []
    missing_pkgs: List[str] = []
    loaded_pkgs: List[str] = []
    seen_loaded: Set[str] = set()
    rerun_needed = False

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
        m_mult = re.search(r"Label `([^`']+)' multiply defined", s)
        if m_mult:
            mult_labels.append(m_mult.group(1))
        if re.search(r"Rerun to get cross-references right|Label\(s\) may have changed|Rerun to get outlines right|Table widths have changed", s):
            rerun_needed = True
        m_ov = re.match(r"Overfull \\(hbox|vbox) \(([0-9.]+)pt too (wide|high)\)(.*)", s)
        if m_ov:
            pt = float(m_ov.group(2))
            if pt >= 4.0:
                overfull.append({"box": m_ov.group(1), "overflow_pt": pt, "detail": s[:140]})
        m_ver = re.match(r"^(Document Class|Package):\s+(\S+.*)$", s)
        if m_ver:
            entry = f"{m_ver.group(1)}: {m_ver.group(2)[:100]}"
            if entry not in seen_loaded and len(loaded_pkgs) < 40:
                seen_loaded.add(entry)
                loaded_pkgs.append(entry)

    # Deduplicate cascading errors: keep first occurrence per (file, category)
    primary_root_causes: List[Dict[str, Any]] = []
    seen_root: Set[Tuple[Optional[str], str]] = set()
    for err in fatal_errors:
        key = (err.get("file"), err["category"])
        if key not in seen_root:
            seen_root.add(key)
            primary_root_causes.append(err)

    return {
        "primary_root_causes": primary_root_causes[:15],
        "fatal_errors": fatal_errors[:25],
        "missing_packages_or_cls": sorted(set(missing_pkgs)),
        "undefined_references": sorted(set(undef_refs)),
        "undefined_citations": sorted(set(undef_cites)),
        "multiply_defined_labels": sorted(set(mult_labels)),
        "rerun_needed": rerun_needed,
        "overfull_boxes_ge_4pt": overfull[:25],
        "loaded_packages_and_classes": loaded_pkgs,
    }


def parse_blg_log(blg_text: str) -> Dict[str, Any]:
    bib_errors: List[str] = []
    bib_warnings: List[str] = []
    missing_entries: List[str] = []
    duplicate_keys: List[str] = []

    for ln in blg_text.splitlines():
        s = ln.strip()
        if not s:
            continue
        m_miss = re.search(r"I didn't find a database entry for \"([^\"]+)\"", s)
        if m_miss:
            missing_entries.append(m_miss.group(1))
        m_biber_miss = re.search(r"WARN - I didn't find a database entry for '([^']+)'", s)
        if m_biber_miss:
            missing_entries.append(m_biber_miss.group(1))
        m_dup = re.search(r"(?:Repeated entry|Duplicate entry key)[:\s']*([^\s'\"]+)", s, re.IGNORECASE)
        if m_dup:
            duplicate_keys.append(m_dup.group(1))
        if s.startswith("Warning--") or s.startswith("WARN - "):
            bib_warnings.append(s[:160])
        elif s.startswith("ERROR - ") or "error message" in s.lower() or s.startswith("I couldn't open"):
            bib_errors.append(s[:160])

    return {
        "bib_errors": bib_errors[:20],
        "bib_warnings": bib_warnings[:25],
        "missing_entries": sorted(set(missing_entries)),
        "duplicate_bib_keys": sorted(set(duplicate_keys)),
    }


def _scan_pdf_text_pages(pages_text: List[str]) -> Tuple[List[int], List[Dict[str, Any]]]:
    blank_pages: List[int] = []
    unresolved: List[Dict[str, Any]] = []
    for i, txt in enumerate(pages_text):
        if len(txt.strip()) < 10:
            blank_pages.append(i + 1)
        for m in re.finditer(r"(?:\?\?|\[[?]\])", txt):
            ctx = txt[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")
            unresolved.append({"page": i + 1, "marker": m.group(0), "context": ctx})
    return blank_pages, unresolved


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
    else:
        pdfinfo_bin = shutil.which("pdfinfo")
        if pdfinfo_bin:
            proc_info = subprocess.run([pdfinfo_bin, str(pdf_path)], capture_output=True, text=True, timeout=15, check=False)
            m_pg = re.search(r"^Pages:\s+(\d+)", proc_info.stdout or "", re.MULTILINE)
            if m_pg:
                page_count = int(m_pg.group(1))
        pdftotext_bin = shutil.which("pdftotext")
        if pdftotext_bin:
            proc_txt = subprocess.run([pdftotext_bin, str(pdf_path), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
            pages = (proc_txt.stdout or "").split("\f")
            if pages and pages[-1] == "":
                pages = pages[:-1]
            if page_count == 0:
                page_count = len(pages)
            blank_pages, unresolved = _scan_pdf_text_pages(pages)
        if preview_dir and shutil.which("pdftoppm"):
            preview_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run([shutil.which("pdftoppm"), "-png", "-r", "150", "-l", str(max_pages), str(pdf_path), str(preview_dir / "page")], capture_output=True, timeout=60, check=False)  # type: ignore
            previews = sorted(str(p) for p in preview_dir.glob("page*.png"))
            if page_count == 0:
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
    reproduce_commands: List[str] = []

    def exec_pass(cmd: List[str], cmd_display: str, label: str) -> int:
        proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=False)
        passes.append({"step": label, "command": cmd_display, "returncode": proc.returncode})
        reproduce_commands.append(cmd_display)
        return proc.returncode

    tex_cmd = [eng_bin, "-interaction=nonstopmode", "-file-line-error", tex_path.name]
    tex_cmd_str = f"{engine} -interaction=nonstopmode -file-line-error {tex_path.name}"
    log_path = work_dir / f"{stem}.log"
    blg_path = work_dir / f"{stem}.blg"
    pdf_path = work_dir / f"{stem}.pdf"

    # Pass 1 (fail-fast if fatal error prevents PDF/AUX generation!)
    rc1 = exec_pass(tex_cmd, tex_cmd_str, "pass_1")
    diag1 = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
    fatal_stop = (rc1 != 0 and not pdf_path.is_file())

    rc_final = rc1
    bib_diag: Dict[str, Any] = {}
    if not fatal_stop:
        if uses_biblatex and shutil.which("biber"):
            exec_pass([shutil.which("biber"), stem], f"biber {stem}", "biber")  # type: ignore
        elif uses_bibtex and shutil.which("bibtex"):
            exec_pass([shutil.which("bibtex"), stem], f"bibtex {stem}", "bibtex")  # type: ignore
        if blg_path.is_file():
            bib_diag = parse_blg_log(blg_path.read_text(encoding="utf-8", errors="replace"))

        rc_final = exec_pass(tex_cmd, tex_cmd_str, "pass_2")
        diag2 = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
        if uses_bibtex or uses_biblatex or diag2.get("undefined_references") or diag2.get("undefined_citations") or diag2.get("rerun_needed"):
            rc_final = exec_pass(tex_cmd, tex_cmd_str, "pass_3")
            diag3 = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else {}
            if diag3.get("rerun_needed") or diag3.get("undefined_references") or diag3.get("undefined_citations"):
                rc_final = exec_pass(tex_cmd, tex_cmd_str, "pass_4")

    log_diag = parse_latex_log(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else diag1
    pdf_audit = _audit_and_render_pdf(pdf_path, preview_dir)

    compile_ok = (rc_final == 0 and pdf_audit["exists"] and len(log_diag.get("fatal_errors") or []) == 0)
    rep = {
        "compile_succeeded": compile_ok,
        "stopped_early_on_pass1_error": fatal_stop,
        "engine": engine,
        "engine_version": _cmd_ver(engine),
        "passes": passes,
        "reproduce_commands": reproduce_commands,
        "pdf_path": str(pdf_path) if pdf_audit["exists"] else None,
        "log_diagnostics": log_diag,
        "bib_diagnostics": bib_diag,
        "pdf_audit": pdf_audit,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def run_diff(orig_dir: Path, new_dir: Path, out_path: Path) -> Dict[str, Any]:
    def collect(root: Path) -> Dict[str, Path]:
        if not root.is_dir():
            return {}
        return {
            p.relative_to(root).as_posix(): p
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix.lower() in TEX_EXTENSIONS
        }

    orig_map = collect(orig_dir)
    new_map = collect(new_dir)
    all_keys = sorted(set(orig_map.keys()) | set(new_map.keys()))
    records: List[Dict[str, Any]] = []

    for rel in all_keys:
        op = orig_map.get(rel)
        np = new_map.get(rel)
        if op is None and np is not None:
            new_lines = np.read_text(encoding="utf-8", errors="replace").splitlines()
            records.append({
                "file": rel,
                "status": "added",
                "added_lines": len(new_lines),
                "removed_lines": 0,
                "hunks": [{"orig_start": 0, "orig_count": 0, "new_start": 1, "new_count": len(new_lines), "range": f"{rel}:L1-L{len(new_lines)}", "preview": "\n".join(f"+{ln}" for ln in new_lines[:10])}],
            })
        elif np is None and op is not None:
            old_lines = op.read_text(encoding="utf-8", errors="replace").splitlines()
            records.append({
                "file": rel,
                "status": "removed",
                "added_lines": 0,
                "removed_lines": len(old_lines),
                "hunks": [{"orig_start": 1, "orig_count": len(old_lines), "new_start": 0, "new_count": 0, "range": f"{rel}:L1-L{len(old_lines)}", "preview": ""}],
            })
        elif op is not None and np is not None:
            old_lines = op.read_text(encoding="utf-8", errors="replace").splitlines()
            new_lines = np.read_text(encoding="utf-8", errors="replace").splitlines()
            if old_lines == new_lines:
                continue
            udiff = list(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=1, lineterm=""))
            hunks: List[Dict[str, Any]] = []
            cur_hunk: Optional[Dict[str, Any]] = None
            cur_lines: List[str] = []
            added, removed = 0, 0
            for dln in udiff[2:]:
                m_h = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", dln)
                if m_h:
                    if cur_hunk is not None:
                        cur_hunk["preview"] = "\n".join(cur_lines[:12])
                        hunks.append(cur_hunk)
                    os_, oc = int(m_h.group(1)), int(m_h.group(2) or "1")
                    ns_, nc = int(m_h.group(3)), int(m_h.group(4) or "1")
                    end_l = ns_ + max(nc - 1, 0)
                    cur_hunk = {"orig_start": os_, "orig_count": oc, "new_start": ns_, "new_count": nc, "range": f"{rel}:L{ns_}-L{end_l}", "preview": ""}
                    cur_lines = []
                else:
                    if dln.startswith("+") and not dln.startswith("+++"):
                        added += 1
                    elif dln.startswith("-") and not dln.startswith("---"):
                        removed += 1
                    cur_lines.append(dln)
            if cur_hunk is not None:
                cur_hunk["preview"] = "\n".join(cur_lines[:12])
                hunks.append(cur_hunk)
            records.append({"file": rel, "status": "modified", "added_lines": added, "removed_lines": removed, "hunks": hunks[:20]})

    rep = {
        "orig_dir": str(orig_dir),
        "new_dir": str(new_dir),
        "changed_file_count": len(records),
        "change_records": records,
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
        _, tree_files = _expand_tex_tree(tex_path)
        for tf in tree_files:
            clean = _strip_comments(tf.read_text(encoding="utf-8", errors="replace"))
            stack: List[Tuple[str, int]] = []
            for lno, ln in enumerate(clean.splitlines(), start=1):
                for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", ln):
                    k, env = m.group(1), m.group(2).strip()
                    if k == "begin":
                        stack.append((env, lno))
                    elif not stack or stack[-1][0] != env:
                        errors.append(f"{tf.name}:{lno}: mismatched \\end{{{env}}}")
                    else:
                        stack.pop()
            for env, lno in stack:
                errors.append(f"{tf.name}:{lno}: unclosed \\begin{{{env}}}")
            if "\\resizebox" in clean:
                warnings.append(f"{tf.name}: found \\resizebox scaling hack; prefer tabularx/p{{}} columns when possible.")

    br: Optional[Dict[str, Any]] = None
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
        if br is not None and res.get("status") == "success" and not br.get("compile_succeeded"):
            errors.append("Honesty gate violation: result.json has status='success' while build_report.compile_succeeded is False; set status='partial' and record the blocker in uncertainty.")
        if "change_records" in res and not isinstance(res["change_records"], list):
            errors.append("result.json 'change_records' must be a list.")
        if "build_environment" not in res:
            warnings.append("Recommended 'build_environment' (engine, version, passes/reproduce_commands, packages) missing in result.json")
        elif isinstance(res["build_environment"], dict):
            be = res["build_environment"]
            if "engine" not in be or ("passes" not in be and "reproduce_commands" not in be):
                warnings.append("build_environment should include 'engine' and 'passes' or 'reproduce_commands'.")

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
    parser = argparse.ArgumentParser(description="Adaptive LaTeX inspection, converged build, diff provenance, PDF audit & validation.")
    parser.add_argument("--mode", required=True, choices=["inspect", "build", "diff", "validate"])
    parser.add_argument("--input-dir", default=".")
    parser.add_argument("--digest-out", default=None)
    parser.add_argument("--tex", default=None)
    parser.add_argument("--engine", default="auto", choices=["auto", "pdflatex", "xelatex", "lualatex"])
    parser.add_argument("--preview-dir", default=None)
    parser.add_argument("--orig-dir", default=None)
    parser.add_argument("--new-dir", default=None)
    parser.add_argument("--build-report", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "inspect":
        rep = run_inspect(Path(args.input_dir), Path(args.out), Path(args.digest_out) if args.digest_out else None)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    if args.mode == "build":
        rep = run_build(Path(args.tex), args.engine, Path(args.preview_dir) if args.preview_dir else None, Path(args.out))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["compile_succeeded"] else 1
    if args.mode == "diff":
        rep = run_diff(Path(args.orig_dir), Path(args.new_dir), Path(args.out))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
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
