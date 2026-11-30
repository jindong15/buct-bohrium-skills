#!/usr/bin/env python3
"""
polish_guard_and_diff.py — Source draft inspector and deterministic
semantic-preservation auditor for Writing 02 (Academic Language Polishing).

Modes:
  --mode inspect : Scans /input/ manuscript, segments sentences, inventories
                   protected numbers, citations, LaTeX commands, Fig/Table refs,
                   acronyms, hedges, negations, and informal/hype cues.
  --mode verify  : Audits polished output + sentence-level change_log + result.json
                   for 100% numeric/citation/LaTeX invariance, hedge-strength
                   conservation, negation retention, glossary consistency, and
                   Harbor output_contract compliance.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d+(?:\.\d+)?(?![A-Za-z0-9_])")
CITE_RE = re.compile(r"\\cite[a-z]*\{[^}]+\}|\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]")
REF_RE = re.compile(r"\\ref\{[^}]+\}|\\eqref\{[^}]+\}|\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq(?:uation)?\.?)\s*[A-Za-z]?\d+(?:[.\-]\d+)?", re.IGNORECASE)
ACR_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{4,60}?)\s*\(([A-Z][A-Za-z0-9\-]{1,12})\)")
WEAK_HEDGE_RE = re.compile(r"\b(?:may|might|could|suggest(?:s|ed)?|indicate(?:s|ed)?|appear(?:s|ed)?\s+to|correlat(?:es?|ed)\s+with|associated\s+with|likely|potentially|approximately)\b", re.IGNORECASE)
STRONG_CLAIM_RE = re.compile(r"\b(?:proves?|proved|proven|conclusively\s+demonstrates?|undoubtedly|definitely|always|never\s+fails|causes?|caused|guarantees?|groundbreaking|revolutionary|unprecedented)\b", re.IGNORECASE)
NEG_RE = re.compile(r"\b(?:not|never|no\s+significant|cannot|without|neither|nor|fail(?:s|ed)?\s+to|unable\s+to|lack(?:s|ed)?)\b|(?:并未|并不|未|无法|未能|没有显著)", re.IGNORECASE)
HYPE_RE = re.compile(r"\b(?:very|really|huge|amazing|groundbreaking|revolutionary|unprecedented|obviously|clearly\s+proves|best\s+ever)\b", re.IGNORECASE)


def _split_sentences(text: str) -> List[str]:
    out: List[str] = []
    for para in re.split(r"\r?\n\s*\r?\n", text.strip()):
        p = para.strip()
        if not p:
            continue
        # Split on sentence boundaries while avoiding abbreviations like Fig. / et al. / e.g.
        parts = re.split(r"(?<!\bFig)(?<!\bTab)(?<!\bEq)(?<!\bal)(?<!\be\.g)(?<!\bi\.e)(?<=[.!?。！？])\s+", p)
        for s in parts:
            sc = s.strip()
            if sc:
                out.append(sc)
    return out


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
    return keys


def _load_source_text(input_dir: Path) -> Tuple[str, List[str], Dict[str, Any]]:
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_p = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}

    chunks: List[str] = []
    used: List[str] = []
    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".md", ".txt", ".tex"):
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
            used.append(str(p.relative_to(input_dir)))
        elif p.suffix.lower() == ".json":
            data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            if isinstance(data, dict):
                for k in ("manuscript", "draft", "source_text", "text", "abstract", "body"):
                    if isinstance(data.get(k), str) and data[k].strip():
                        chunks.append(data[k].strip())
                        used.append(f"{p.relative_to(input_dir)}#{k}")
                if isinstance(data.get("paragraphs"), list):
                    for it in data["paragraphs"]:
                        t = it.get("text") if isinstance(it, dict) else (it if isinstance(it, str) else "")
                        if t and t.strip():
                            chunks.append(t.strip())
                    used.append(f"{p.relative_to(input_dir)}#paragraphs")
    return "\n\n".join(chunks).strip(), used, case_data


def run_inspect(input_dir: Path, out_path: Path) -> Dict[str, Any]:
    text, used_files, case_data = _load_source_text(input_dir)
    sentences = _split_sentences(text)
    acronyms: Dict[str, str] = {}
    for m in ACR_RE.finditer(text):
        full, acr = re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()
        if 2 <= len(full.split()) <= 8 and acr not in acronyms:
            acronyms[acr] = full

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "source_files": used_files,
        "char_count": len(text),
        "sentence_count": len(sentences),
        "protected_numbers": sorted(set(NUM_RE.findall(text))),
        "protected_citations": sorted(set(CITE_RE.findall(text))),
        "protected_refs": sorted(set(REF_RE.findall(text))),
        "acronyms": acronyms,
        "hype_or_informal_hits": sorted(set(m.group(0).lower() for m in HYPE_RE.finditer(text))),
        "sentences": [{"sentence_id": f"S{i:03d}", "text": s} for i, s in enumerate(sentences, start=1)],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"sentence_count": len(sentences), "protected_numbers": len(payload["protected_numbers"]), "protected_citations": len(payload["protected_citations"]), "acronyms": len(acronyms)}


def run_verify(source_audit_path: Path, bundle_path: Path, result_path: Optional[Path], case_path: Optional[Path], out_path: Optional[Path]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    src = json.loads(source_audit_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))

    polished = str(bnd.get("polished_text") or "").strip()
    if not polished:
        errors.append("bundle missing non-empty 'polished_text'")

    # 1. Global protected token invariance
    pol_nums = set(NUM_RE.findall(polished))
    pol_cites = set(CITE_RE.findall(polished))
    pol_refs = set(REF_RE.findall(polished))

    missing_nums = sorted(n for n in (src.get("protected_numbers") or []) if n not in pol_nums)
    missing_cites = sorted(c for c in (src.get("protected_citations") or []) if c not in pol_cites)
    missing_refs = sorted(r for r in (src.get("protected_refs") or []) if r not in pol_refs)
    if missing_nums:
        errors.append(f"Altered or dropped numeric literal(s) in polished text: {missing_nums}")
    if missing_cites:
        errors.append(f"Altered or dropped citation marker(s): {missing_cites}")
    if missing_refs:
        errors.append(f"Altered or dropped Figure/Table/Eq reference(s): {missing_refs}")

    # 2. Sentence-level change_log semantic & hedge conservation audit
    changelog = bnd.get("change_log") or []
    if not isinstance(changelog, list) or not changelog:
        errors.append("Missing non-empty sentence-level 'change_log'")
    else:
        for i, item in enumerate(changelog):
            sid = item.get("sentence_id") or f"entry_{i+1}"
            orig = str(item.get("original") or "")
            rev = str(item.get("revised") or "")
            if not orig or not rev:
                errors.append(f"[{sid}] change_log item missing 'original' or 'revised'")
                continue
            if orig.strip() != rev.strip():
                if not item.get("edit_type") or not item.get("rationale"):
                    errors.append(f"[{sid}] modified sentence missing 'edit_type' or 'rationale'")

            # Check hedge strengthening (weak hedge in original -> strong/causal claim in revised!)
            if WEAK_HEDGE_RE.search(orig) and not STRONG_CLAIM_RE.search(orig) and STRONG_CLAIM_RE.search(rev):
                errors.append(f"[{sid}] Hedge-strength violation: hedged original strengthened to absolute/causal wording in revised.")
            # Check negation loss
            if NEG_RE.search(orig) and not NEG_RE.search(rev):
                errors.append(f"[{sid}] Negation loss: original contains negation cue absent in revised.")
            # Check hype introduction
            if HYPE_RE.search(rev) and not HYPE_RE.search(orig):
                warnings.append(f"[{sid}] Promotional/informal wording introduced in revised text.")

    # 3. Glossary consistency check
    for g in (bnd.get("glossary") or []):
        pref = str(g.get("preferred") or g.get("target_term") or "").strip()
        for bad_var in (g.get("avoid_variants") or []):
            bv = str(bad_var).strip()
            if bv and bv != pref and re.search(rf"\b{re.escape(bv)}\b", polished):
                errors.append(f"Glossary inconsistency: deprecated variant '{bv}' remains in polished text (expected '{pref}').")

    # 4. Harbor result.json contract check
    contract_keys: Set[str] = set()
    if result_path:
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

    rep = {
        "passed": len(errors) == 0,
        "change_log_entries": len(changelog),
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and verify academic language polishing.")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--source-audit", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    rep = run_verify(
        Path(args.source_audit),
        Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
