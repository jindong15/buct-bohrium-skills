#!/usr/bin/env python3
"""
extract_method_stats.py — Anchored full-text & table indexer + methodological/statistical
inventory builder for Review Method & Stats Audit (challenge-9e7302fd).

Pure Python 3.8+ stdlib (+ optional pymupdf for PDFs, zipfile/xml for DOCX).
Produces:
  - anchored_document.json: section/paragraph/sentence/table anchors
  - stats_inventory.json: sample sizes, tests, p-values, CI/SD/SE, design cues, arithmetic checks
  - audit_digest.md: compact <= 3 KB summary
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff\(])")
SAMPLE_N_RE = re.compile(r"\b[Nn]\s*=\s*(\d+)\b|样本量(?:为|共)?\s*(\d+)")
PVAL_RE = re.compile(r"\bp\s*([<=>≤≥])\s*(0?\.\d+|1(?:\.0+)?)\b", re.IGNORECASE)
CI_RE = re.compile(r"\b(?:95%\s*CI|CI\s*95%|置信区间)\b[^.;\n]{0,45}", re.IGNORECASE)
STAT_TEST_RE = re.compile(
    r"\b(?:t-?test|ANOVA|Mann-?Whitney|Wilcoxon|Chi-?square|Fisher(?:'s)?|Kruskal-?Wallis|"
    r"linear\s+regression|logistic\s+regression|Cox\s+proportional|Pearson|Spearman|Bonferroni|FDR|"
    r"mixed-?effects|Kaplan-?Meier|paired\s+t|Student(?:'s)?\s+t)\b|"
    r"(?:t检验|方差分析|卡方检验|秩和检验|回归分析|相关性分析|生存分析|校正)",
    re.IGNORECASE,
)
DESIGN_CUE_RE = re.compile(
    r"\b(?:randomized|non-?randomized|double-?blind|single-?blind|open-?label|cohort|case-?control|"
    r"cross-?sectional|retrospective|prospective|RCT|placebo|crossover)\b|"
    r"(?:随机对照|盲法|队列研究|病例对照|横断面|回顾性|前瞻性|非随机|盲态)",
    re.IGNORECASE,
)
MISSING_POWER_CUE_RE = re.compile(
    r"\b(?:power|alpha|beta|attrition|drop-?out|missing\s+data|imputation|complete-?case|intention-?to-?treat|ITT)\b|"
    r"(?:检验效能|把握度|样本量估算|失访|脱落|缺失值|插补|意向性治疗)",
    re.IGNORECASE,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.add(it)
            elif isinstance(it, dict) and isinstance(it.get("name"), str):
                keys.add(it["name"])
    return sorted(keys)


def _split_sents(text: str) -> List[str]:
    parts = [s.strip() for s in SENT_SPLIT_RE.split(text.strip()) if s.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


def _read_docx(path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    paras: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    warnings: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        sec = "Document"
        p_idx = 0
        for p in root.findall(".//w:body/w:p", ns):
            txt = re.sub(r"\s+", " ", "".join(t.text for t in p.findall(".//w:t", ns) if t.text)).strip()
            if not txt:
                continue
            ps = p.find("./w:pPr/w:pStyle", ns)
            if ps is not None and ("Heading" in ps.attrib.get(f"{{{ns['w']}}}val", "") or "Title" in ps.attrib.get(f"{{{ns['w']}}}val", "")):
                sec = txt[:80]
            p_idx += 1
            pid = f"P{p_idx:03d}"
            sents = [{"sent_id": f"{pid}-S{i:02d}", "text": st} for i, st in enumerate(_split_sents(txt), 1)]
            paras.append({"para_id": pid, "section": sec, "file": path.name, "text": txt, "sentences": sents})
        for t_idx, tbl in enumerate(root.findall(".//w:body/w:tbl", ns), 1):
            rows = []
            for tr in tbl.findall("./w:tr", ns):
                row = [re.sub(r"\s+", " ", "".join(t.text for t in tc.findall(".//w:t", ns) if t.text)).strip() for tc in tr.findall("./w:tc", ns)]
                rows.append(row)
            tables.append({"table_id": f"T{t_idx:02d}", "file": path.name, "rows": rows})
    except Exception as exc:
        warnings.append(f"DOCX read failed ({path.name}): {exc}")
    return paras, tables, warnings


def _read_pdf(path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    paras: List[Dict[str, Any]] = []
    warnings: List[str] = []
    if importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(path))
        if doc.needs_pass:
            doc.close()
            return [], [f"Encrypted PDF: {path.name}"]
        p_idx = 0
        for pno in range(len(doc)):
            txt = doc[pno].get_text("text").strip()
            if len(txt) < 25:
                warnings.append(f"Low text layer on page {pno + 1} of {path.name}; may be scanned.")
            for block in re.split(r"\n\s*\n", txt):
                clean = re.sub(r"\s+", " ", block).strip()
                if len(clean) < 5:
                    continue
                p_idx += 1
                pid = f"P{p_idx:03d}"
                sents = [{"sent_id": f"{pid}-S{i:02d}", "text": st} for i, st in enumerate(_split_sents(clean), 1)]
                paras.append({"para_id": pid, "section": f"Page {pno + 1}", "page": pno + 1, "file": path.name, "text": clean, "sentences": sents})
        doc.close()
        return paras, warnings
    warnings.append(f"PDF backend unavailable for {path.name}; inspect JSON/text inputs or render images.")
    return [], warnings


def _read_text_md(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    paras: List[Dict[str, Any]] = []
    sec = "Document"
    for idx, blk in enumerate(re.split(r"\r?\n\s*\r?\n", raw), 1):
        c = blk.strip()
        if not c:
            continue
        if c.startswith("#"):
            sec = c.lstrip("#").strip()[:80]
        pid = f"P{idx:03d}"
        sents = [{"sent_id": f"{pid}-S{i:02d}", "text": st} for i, st in enumerate(_split_sents(c), 1)]
        paras.append({"para_id": pid, "section": sec, "file": path.name, "text": c, "sentences": sents})
    return paras


def _read_json_doc(path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    paras: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    p_idx = 0

    def add_p(txt: str, sec: str, pid: Optional[str] = None) -> None:
        nonlocal p_idx
        clean = txt.strip()
        if not clean:
            return
        p_idx += 1
        use_pid = str(pid or f"P{p_idx:03d}")
        sents = [{"sent_id": f"{use_pid}-S{i:02d}", "text": st} for i, st in enumerate(_split_sents(clean), 1)]
        paras.append({"para_id": use_pid, "section": sec, "file": path.name, "text": clean, "sentences": sents})

    if isinstance(data, dict):
        if isinstance(data.get("title"), str):
            add_p(data["title"], "Title", "title")
        if isinstance(data.get("abstract"), str):
            add_p(data["abstract"], "Abstract", "abstract")
        for key in ("paragraphs", "sections", "manuscript", "blocks"):
            val = data.get(key)
            if isinstance(val, str):
                for p in _read_text_md_str(val, path.name, start_idx=p_idx + 1):
                    p_idx += 1
                    paras.append(p)
            elif isinstance(val, list):
                for it in val:
                    if isinstance(it, str):
                        add_p(it, "Body")
                    elif isinstance(it, dict):
                        sec = str(it.get("section") or it.get("heading") or it.get("title") or "Body")
                        if isinstance(it.get("paragraphs"), list):
                            for sub in it["paragraphs"]:
                                add_p(sub if isinstance(sub, str) else str(sub.get("text", "")), sec, sub.get("id") if isinstance(sub, dict) else None)
                        else:
                            add_p(str(it.get("text") or it.get("content") or ""), sec, it.get("para_id") or it.get("id"))
        if isinstance(data.get("tables"), list):
            for ti, tb in enumerate(data["tables"], 1):
                tables.append(tb if isinstance(tb, dict) else {"table_id": f"T{ti:02d}", "raw": tb})
    return paras, tables


def _read_text_md_str(raw: str, fname: str, start_idx: int = 1) -> List[Dict[str, Any]]:
    paras: List[Dict[str, Any]] = []
    sec = "Document"
    idx = start_idx - 1
    for blk in re.split(r"\r?\n\s*\r?\n", raw):
        c = blk.strip()
        if not c:
            continue
        if c.startswith("#"):
            sec = c.lstrip("#").strip()[:80]
        idx += 1
        pid = f"P{idx:03d}"
        sents = [{"sent_id": f"{pid}-S{i:02d}", "text": st} for i, st in enumerate(_split_sents(c), 1)]
        paras.append({"para_id": pid, "section": sec, "file": fname, "text": c, "sentences": sents})
    return paras


def extract(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    all_paras: List[Dict[str, Any]] = []
    all_tables: List[Dict[str, Any]] = []
    warnings: List[str] = []
    source_files: List[str] = []
    source_hashes: Dict[str, str] = {}

    for dk in ("manuscript", "manuscript_text", "paper_text", "text"):
        v = case_data.get(dk)
        if isinstance(v, str) and v.strip():
            all_paras.extend(_read_text_md_str(v, "case.json", start_idx=len(all_paras) + 1))

    if case_path and case_path.is_file():
        source_hashes[case_path.name] = _sha256(case_path)

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        sfx = p.suffix.lower()
        if sfx in (".json", ".docx", ".md", ".txt", ".pdf"):
            source_hashes[rel] = _sha256(p)
        if sfx == ".json":
            ps, ts = _read_json_doc(p)
            if ps or ts:
                all_paras.extend(ps)
                all_tables.extend(ts)
                source_files.append(rel)
        elif sfx == ".docx":
            ps, ts, ws = _read_docx(p)
            all_paras.extend(ps)
            all_tables.extend(ts)
            warnings.extend(ws)
            source_files.append(rel)
        elif sfx in (".md", ".txt"):
            ps = _read_text_md(p)
            all_paras.extend(ps)
            source_files.append(rel)
        elif sfx == ".pdf":
            ps, ws = _read_pdf(p)
            all_paras.extend(ps)
            warnings.extend(ws)
            source_files.append(rel)

    tables_text = json.dumps(all_tables, ensure_ascii=False)
    full_text = "\n".join(p["text"] for p in all_paras) + ("\n" + tables_text if all_tables else "")
    sample_ns = [int(m.group(1) or m.group(2)) for m in SAMPLE_N_RE.finditer(full_text)]
    pvals = []
    for p in all_paras:
        for s in p["sentences"]:
            for m in PVAL_RE.finditer(s["text"]):
                pvals.append({"anchor": s["sent_id"], "pvalue": f"p {m.group(1)} {m.group(2)}"})
    for t in all_tables:
        tid = str(t.get("table_id") or "T")
        t_str = json.dumps(t, ensure_ascii=False)
        for m in PVAL_RE.finditer(t_str):
            pvals.append({"anchor": tid, "pvalue": f"p {m.group(1)} {m.group(2)}"})

    stat_tests = sorted(set(m.group(0) for m in STAT_TEST_RE.finditer(full_text)))
    design_cues = sorted(set(m.group(0) for m in DESIGN_CUE_RE.finditer(full_text)))
    power_missing_cues = sorted(set(m.group(0) for m in MISSING_POWER_CUE_RE.finditer(full_text)))
    ci_mentions = [m.group(0).strip() for m in CI_RE.finditer(full_text)]

    # Automatic arithmetic cross-checks (N vs subgroup sum; fraction k/N vs % in paragraphs & tables)
    arithmetic_alerts: List[str] = []
    for p in all_paras:
        t = p["text"]
        total_m = re.search(r"\bN\s*=\s*(\d+)\b", t)
        sub_ns = [int(m.group(1)) for m in re.finditer(r"\bn\s*=\s*(\d+)\b", t)]
        if total_m and len(sub_ns) >= 2:
            tot_n = int(total_m.group(1))
            ssum = sum(sub_ns)
            if ssum < tot_n or ssum > tot_n:
                arithmetic_alerts.append(f"{p['para_id']}: subgroup sum {sub_ns} = {ssum} != total N={tot_n}")
        for m in re.finditer(r"\b(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)", t):
            num, den, rep_pct = int(m.group(1)), int(m.group(2)), float(m.group(3))
            if den > 0:
                calc_pct = round(100.0 * num / den, 1)
                if abs(calc_pct - rep_pct) >= 1.0:
                    arithmetic_alerts.append(f"{p['para_id']}: fraction {num}/{den} = {calc_pct}% != reported {rep_pct}%")

    for tb in all_tables:
        tid = str(tb.get("table_id") or "T")
        for r_idx, row in enumerate(tb.get("rows") or [], 1):
            row_txt = " ".join(str(c) for c in row) if isinstance(row, list) else str(row)
            for m in re.finditer(r"\b(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)", row_txt):
                num, den, rep_pct = int(m.group(1)), int(m.group(2)), float(m.group(3))
                if den > 0:
                    calc_pct = round(100.0 * num / den, 1)
                    if abs(calc_pct - rep_pct) >= 1.0:
                        arithmetic_alerts.append(f"{tid}-R{r_idx}: fraction {num}/{den} = {calc_pct}% != reported {rep_pct}%")

    # Advisory methodological / reporting alerts (signals for human/LLM verification)
    method_alerts: List[str] = []
    if (
        re.search(r"paired|repeated\s+measures|longitudinal|配对|重复测量|前后对比", full_text, re.I)
        and re.search(r"unpaired(?:\s+Student(?:'s)?)?\s+t-?test|independent(?:-|\s+sample)?\s+t-?test|独立样本\s*t检验", full_text, re.I)
        and not re.search(r"paired\s+t-?test|mixed-?effects|Wilcoxon|配对\s*t检验", full_text, re.I)
    ):
        method_alerts.append("Paired/repeated-measures design cues co-occur with independent/unpaired t-test without paired/mixed-effects test.")
    if len(pvals) >= 4 and not re.search(r"Bonferroni|FDR|Holm|Tukey|multiple\s+comp|多重比较", full_text, re.I):
        method_alerts.append(f"Detected {len(pvals)} p-values without explicit multiple-comparison adjustment mention.")
    if pvals and not any(pv["pvalue"].startswith("p =") for pv in pvals) and not ci_mentions:
        method_alerts.append("Only threshold p-values (e.g., p < 0.05) detected with no exact p-values or CI mentions.")

    # Check common reporting completeness signals (advisory signals, NOT automatic errors)
    completeness = {
        "has_design_keywords": bool(design_cues),
        "has_sample_size": bool(sample_ns),
        "has_power_or_missing_discussion": bool(power_missing_cues),
        "has_exact_pvalues": any(pv["pvalue"].startswith("p =") for pv in pvals),
        "has_confidence_intervals": bool(ci_mentions),
        "has_multiple_comparison_mention": bool(re.search(r"Bonferroni|FDR|Holm|Tukey|multiple\s+comp|多重比较", full_text, re.I)),
    }

    doc_payload = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "output_contract_keys": _extract_contract_keys(case_data),
        "source_files": source_files,
        "source_hashes": source_hashes,
        "paragraph_count": len(all_paras),
        "table_count": len(all_tables),
        "warnings": warnings,
        "arithmetic_alerts": arithmetic_alerts,
        "method_alerts": method_alerts,
        "paragraphs": all_paras,
        "tables": all_tables,
    }
    inv_payload = {
        "case_id": doc_payload["case_id"],
        "source_hashes": source_hashes,
        "sample_sizes_found": sample_ns[:30],
        "arithmetic_alerts": arithmetic_alerts,
        "method_alerts": method_alerts,
        "design_cues": design_cues,
        "statistical_tests": stat_tests,
        "pvalues": pvals[:40],
        "ci_mentions": ci_mentions[:20],
        "power_and_missing_cues": power_missing_cues,
        "reporting_signals": completeness,
    }

    (out_dir / "anchored_document.json").write_text(json.dumps(doc_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "stats_inventory.json").write_text(json.dumps(inv_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    lines = [
        f"# Method & Stats Audit Digest (`case_id={doc_payload['case_id']}`)",
        f"- **Files**: {source_files} | **Paragraphs**: {len(all_paras)} | **Tables**: {len(all_tables)}",
        f"- **Required `output_contract` fields**: `{doc_payload['output_contract_keys']}`",
        "\n## Extracted Statistical Inventory",
        f"- **Design cues**: {design_cues}",
        f"- **Sample sizes (N=)**: {sample_ns[:15]} | **Arithmetic alerts**: {arithmetic_alerts}",
        f"- **Method alerts (advisory)**: {method_alerts}",
        f"- **Statistical tests**: {stat_tests}",
        f"- **CI mentions**: {len(ci_mentions)} | **Power/missing-data mentions**: {power_missing_cues}",
        f"- **P-values ({len(pvals)})**: {[(pv['anchor'], pv['pvalue']) for pv in pvals[:10]]}",
        "\n## Reporting Completeness Signals (Verify Manually Before Typing)",
    ]
    for k, v in completeness.items():
        lines.append(f"- `{k}`: `{v}`")
    lines.append("\n## Paragraph Index Preview")
    for p in all_paras[:15]:
        lines.append(f"- `{p['para_id']}` [{p['section']}]: {p['text'][:110]}...")
    if warnings:
        lines.append("\n## Ingestion Warnings")
        for w in warnings[:8]:
            lines.append(f"- {w}")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `anchored_document.json` for full text)\n"
    (out_dir / "audit_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": doc_payload["case_id"],
        "paragraph_count": len(all_paras),
        "table_count": len(all_tables),
        "pvalues_found": len(pvals),
        "warnings": warnings,
        "digest_path": str(out_dir / "audit_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract anchored text and statistical inventory.")
    parser.add_argument("--input-dir", required=True, help="Input directory (/input)")
    parser.add_argument("--out-dir", required=True, help="Work directory (/app/work/audit)")
    args = parser.parse_args()
    summary = extract(Path(args.input_dir), Path(args.out_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
