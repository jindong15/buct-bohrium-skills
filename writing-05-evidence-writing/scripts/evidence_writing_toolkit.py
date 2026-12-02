#!/usr/bin/env python3
"""
evidence_writing_toolkit.py — Corpus passage & bibliography indexer + deterministic
claim-to-evidence ledger & strength-calibration auditor for Writing 05.

100% Python 3.8+ stdlib (optional pymupdf/pypdf for PDF corpora).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


PREPRINT_HINTS = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "preprint")
STRONG_OVERCLAIM_RE = re.compile(
    r"\b(?:proves?|proved|proven|conclusively\s+demonstrates?|undoubtedly|definitely|causes?|caused|field\s+consensus|universally\s+established|all\s+studies\s+confirm)\b|(?:确证|绝对证明|领域共识|公认必然|直接导致)",
    re.IGNORECASE,
)
CORR_SOURCE_RE = re.compile(
    r"\b(?:correlat(?:es?|ed)|associated\s+with|observational|retrospective|case\s+report|pilot\s+study|small\s+cohort|n\s*=\s*\d{1,2}\b|preliminary|preprint)\b",
    re.IGNORECASE,
)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _extract_contract_keys(case_data: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "required"):
            if isinstance(oc.get(k), list):
                keys.update(x for x in oc[k] if isinstance(x, str))
        for k in ("properties", "fields"):
            if isinstance(oc.get(k), dict):
                keys.update(oc[k].keys())
        if isinstance(oc.get("fields"), list):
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


def _parse_bib_keys(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,([\s\S]*?)\n\s*\}", text):
        etype, key, body = m.group(1).lower(), m.group(2).strip(), m.group(3)
        title_m = re.search(r"title\s*=\s*[\{\"]([^\}\"]+)[\}\"]", body, re.IGNORECASE)
        title = title_m.group(1).strip() if title_m else ""
        is_pre = any(h in (body + key).lower() for h in PREPRINT_HINTS)
        out.append({"key": key, "entry_type": etype, "title": title, "is_preprint": is_pre})
    return out


def run_inspect(input_dir: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() == "case.json"), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
    contract_keys = sorted(_extract_contract_keys(case_data))

    sources: Dict[str, Dict[str, Any]] = {}
    passages: List[Dict[str, Any]] = []
    all_corpus_chunks: List[str] = []

    for p in files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = str(p.relative_to(input_dir))
        suf = p.suffix.lower()
        if suf == ".bib":
            txt = p.read_text(encoding="utf-8", errors="replace")
            all_corpus_chunks.append(txt)
            for b in _parse_bib_keys(txt):
                sources[b["key"]] = {**b, "file": rel}
        elif suf in (".md", ".txt", ".tex"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            all_corpus_chunks.append(txt)
            src_key = p.stem
            is_pre = any(h in txt.lower() for h in PREPRINT_HINTS)
            sources.setdefault(src_key, {"key": src_key, "file": rel, "entry_type": "document", "is_preprint": is_pre, "title": ""})
            for idx, para in enumerate(re.split(r"\r?\n\s*\r?\n", txt), start=1):
                clean = para.strip()
                if len(clean) >= 15:
                    passages.append({
                        "passage_id": f"{src_key}#P{idx:03d}",
                        "source_key": src_key,
                        "location": f"{rel}:para_{idx}",
                        "text": clean,
                        "has_correlational_or_small_cue": bool(CORR_SOURCE_RE.search(clean)),
                    })
        elif suf == ".json":
            txt = p.read_text(encoding="utf-8", errors="replace")
            all_corpus_chunks.append(txt)
            try:
                jd = json.loads(txt)
            except Exception:
                continue
            items = jd if isinstance(jd, list) else (jd.get("papers") or jd.get("references") or jd.get("sources") or jd.get("documents") or [jd])
            for idx, it in enumerate(items, start=1):
                if not isinstance(it, dict):
                    continue
                k = str(it.get("key") or it.get("id") or it.get("paper_id") or f"{p.stem}_{idx:02d}")
                title = str(it.get("title") or "")
                body = " ".join(str(it.get(f) or "") for f in ("abstract", "text", "content", "excerpt", "findings", "summary")).strip()
                if title or body:
                    is_pre = any(h in (title + body + str(it.get("venue") or "")).lower() for h in PREPRINT_HINTS)
                    sources[k] = {"key": k, "file": rel, "title": title, "is_preprint": is_pre, "entry_type": str(it.get("type") or "paper")}
                    if body:
                        passages.append({
                            "passage_id": f"{k}#abstract_or_body",
                            "source_key": k,
                            "location": f"{rel}:{k}",
                            "text": body,
                            "has_correlational_or_small_cue": bool(CORR_SOURCE_RE.search(body)),
                        })

    # Harvest numeric keys from citations like [1] in text if present
    corpus_blob = "\n".join(all_corpus_chunks)
    index = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "available_source_keys": sorted(sources.keys()),
        "sources": sources,
        "passage_count": len(passages),
        "passages": passages,
        "corpus_text_normalized": _norm_ws(corpus_blob),
    }
    (out_dir / "corpus_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Evidence-Driven Writing Compact Digest",
        f"- **Case ID**: `{index['case_id']}` | **Sources**: {len(sources)} | **Passages**: {len(passages)}",
        f"- **Required `output_contract` keys**: `{contract_keys}`",
        "\n## Available Citation Keys",
    ]
    for k, s in sorted(sources.items()):
        tag = " [PREPRINT]" if s.get("is_preprint") else ""
        lines.append(f"- `{k}`{tag} ({s.get('file')}): {s.get('title', '')[:95]}")
    lines.append("\n## Indexed Passages Preview")
    for ps in passages[:25]:
        caution = " [CORRELATIONAL/SMALL-N]" if ps["has_correlational_or_small_cue"] else ""
        lines.append(f"- `{ps['passage_id']}`{caution}: {ps['text'][:120]}...")
    (out_dir / "evidence_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "source_count": len(sources),
        "passage_count": len(passages),
        "digest_path": str(out_dir / "evidence_digest.md"),
    }


def run_verify(
    index_path: Path,
    bundle_path: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    idx = json.loads(index_path.read_text(encoding="utf-8"))
    bnd = json.loads(bundle_path.read_text(encoding="utf-8"))

    valid_keys: Set[str] = set(idx.get("available_source_keys") or [])
    sources_meta: Dict[str, Dict[str, Any]] = idx.get("sources") or {}
    corpus_norm = idx.get("corpus_text_normalized") or ""
    passages_by_key: Dict[str, List[Dict[str, Any]]] = {}
    for ps in (idx.get("passages") or []):
        passages_by_key.setdefault(ps["source_key"], []).append(ps)

    manuscript = str(bnd.get("manuscript_text") or "").strip()
    if not manuscript:
        errors.append("bundle missing non-empty 'manuscript_text'")

    # 1. Zero hallucinated Pandoc/LaTeX citation keys in manuscript
    cited_in_text = set()
    for m in re.finditer(r"@([A-Za-z0-9_:\-.]+)", manuscript):
        cited_in_text.add(m.group(1))
    for m in re.finditer(r"\\cite[a-z]*\{([^}]+)\}", manuscript):
        for k in m.group(1).split(","):
            if k.strip():
                cited_in_text.add(k.strip())
    unknown_in_text = sorted(k for k in cited_in_text if k not in valid_keys)
    if unknown_in_text:
        errors.append(f"Hallucinated or unindexed citation key(s) in manuscript: {unknown_in_text}")

    # 2. Claim-to-evidence ledger verification
    ledger = bnd.get("claim_ledger") or []
    if not isinstance(ledger, list) or not ledger:
        errors.append("Missing non-empty 'claim_ledger[]' mapping claims to grounded passages.")
    else:
        for i, item in enumerate(ledger, start=1):
            cid = item.get("claim_id") or f"C{i:03d}"
            ctext = str(item.get("claim_text") or "").strip()
            verdict = str(item.get("support_verdict") or "").lower()
            ckeys = item.get("cited_keys") or []
            anchors = item.get("anchors") or []

            if not ctext:
                errors.append(f"[{cid}] Missing 'claim_text'")
                continue

            if verdict == "unsupported":
                continue

            if not anchors:
                errors.append(f"[{cid}] Supported claim missing 'anchors[]' with verbatim source quotes.")
                continue

            # Check every cited key exists & quotes match corpus verbatim
            preprint_only = bool(ckeys) and all((sources_meta.get(k) or {}).get("is_preprint") for k in ckeys)
            corr_source = False
            for k in ckeys:
                if k not in valid_keys:
                    errors.append(f"[{cid}] Unknown source_key '{k}' in cited_keys.")
                if any(p.get("has_correlational_or_small_cue") for p in passages_by_key.get(k, [])):
                    corr_source = True

            for anc in anchors:
                sk = anc.get("source_key")
                q = _norm_ws(str(anc.get("verbatim_quote") or ""))
                if sk and sk not in valid_keys:
                    errors.append(f"[{cid}] Unknown anchor source_key '{sk}'")
                if len(q) < 12:
                    errors.append(f"[{cid}] Anchor verbatim_quote too short/empty (<12 chars).")
                elif corpus_norm and q.lower() not in corpus_norm.lower():
                    errors.append(f"[{cid}] Fabricated or altered verbatim_quote not found in indexed corpus: '{q[:70]}...'")

            # Evidence strength vs claim certainty check
            if STRONG_OVERCLAIM_RE.search(ctext) and (preprint_only or corr_source or len(ckeys) <= 1):
                errors.append(
                    f"[{cid}] Evidence-strength violation: strong causal/consensus claim backed only by single, correlational, small-n, or preprint source."
                )

    # 3. Harbor output_contract verification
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
        "claims_checked": len(ledger),
        "cited_keys_in_manuscript": sorted(cited_in_text),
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
    parser = argparse.ArgumentParser(description="Corpus evidence indexer & claim-grounding auditor (Writing 05).")
    parser.add_argument("--mode", required=True, choices=["inspect", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--index", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out_dir))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    rep = run_verify(
        Path(args.index),
        Path(args.bundle),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out) if args.out else None,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
