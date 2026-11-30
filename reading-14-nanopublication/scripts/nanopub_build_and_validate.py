#!/usr/bin/env python3
"""
nanopub_build_and_validate.py — Atomic claim quality auditor, deterministic
four-graph Nanopublication compiler (TriG + JSON-LD + Markdown), and Harbor
output_contract validator for Reading 14 (Nanopublication).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


CONTROLLED_PREDICATES: Dict[str, str] = {
    "increases": "biolink:increases",
    "decreases": "biolink:decreases",
    "causes": "biolink:causes",
    "inhibits": "biolink:inhibits",
    "treats": "biolink:treats",
    "associated_with": "biolink:associated_with",
    "correlates_with": "biolink:correlated_with",
    "outperforms": "ex:outperforms",
    "achieves": "ex:achieves",
    "measured_as": "ex:measured_as",
    "uses": "ex:uses",
    "interacts_with": "biolink:interacts_with",
    "localized_in": "biolink:located_in",
    "catalyzes": "biolink:catalyzes",
    "supports": "cito:supports",
    "contradicts": "cito:disputes",
    "does_not_affect": "ex:does_not_affect",
}

ALLOWED_EVIDENCE_TYPES = {
    "direct_experimental",
    "statistical_analysis",
    "computational_simulation",
    "indirect_inference",
    "cited_claim",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower()).replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")


def _esc_ttl(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _slug(s: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", s.strip()).strip("_")
    return cleaned[:48] or "entity"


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


def _compile_trig(nanopubs: List[Dict[str, Any]], out_path: Path) -> None:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        "@prefix np: <http://www.nanopub.org/nschema#> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix pav: <http://purl.org/pav/> .",
        "@prefix dct: <http://purl.org/dc/terms/> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix biolink: <https://w3id.org/biolink/vocab/> .",
        "@prefix cito: <http://purl.org/spar/cito/> .",
        "@prefix ex: <https://example.org/scientific-nanopub/> .",
        "",
    ]
    for np_item in nanopubs:
        nid = _slug(str(np_item["nanopub_id"]))
        a = np_item["assertion"]
        ev = np_item["evidence"]
        pr = np_item.get("provenance") or {}
        pred_curie = CONTROLLED_PREDICATES.get(str(a["predicate"]).lower(), f"ex:{_slug(str(a['predicate']))}")
        subj_id = f"ex:{_slug(str(a['subject']))}"
        obj_val = f'"{_esc_ttl(str(a["object"]))}"'
        content_hash = hashlib.sha256(json.dumps(a, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

        lines.extend([
            f"ex:{nid}_Head {{",
            f"  ex:{nid} a np:Nanopublication ;",
            f"    np:hasAssertion ex:{nid}_assertion ;",
            f"    np:hasProvenance ex:{nid}_provenance ;",
            f"    np:hasPublicationInfo ex:{nid}_pubinfo .",
            "}",
            f"ex:{nid}_assertion {{",
            f"  {subj_id} rdfs:label \"{_esc_ttl(str(a['subject']))}\" ;",
            f"    {pred_curie} {obj_val} ;",
            f"    ex:claimText \"{_esc_ttl(str(a.get('claim_text') or ''))}\" ;",
            f"    ex:conditions \"{_esc_ttl(str(a.get('conditions') or 'unreported'))}\" ;",
            f"    ex:polarity \"{_esc_ttl(str(a.get('polarity') or 'positive'))}\" .",
            "}",
            f"ex:{nid}_provenance {{",
            f"  ex:{nid}_assertion prov:wasDerivedFrom ex:source_{_slug(str(ev.get('source_id') or 'paper'))} ;",
            f"    ex:evidenceType \"{_esc_ttl(str(ev.get('evidence_type') or 'direct_experimental'))}\" ;",
            f"    ex:paragraphId \"{_esc_ttl(str(ev.get('paragraph_id') or ''))}\" ;",
            f"    prov:value \"{_esc_ttl(str(ev.get('quote') or ''))}\" ;",
            f"    dct:bibliographicCitation \"{_esc_ttl(str(pr.get('doi') or pr.get('paper_title') or 'unreported'))}\" .",
            "}",
            f"ex:{nid}_pubinfo {{",
            f"  ex:{nid} dct:created \"{now_iso}\"^^xsd:dateTime ;",
            f"    pav:version \"1.0\" ;",
            f"    ex:contentDigest \"{content_hash}\" .",
            "}",
            "",
        ])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def _compile_jsonld(nanopubs: List[Dict[str, Any]], out_path: Path) -> None:
    doc = {
        "@context": {
            "np": "http://www.nanopub.org/nschema#",
            "prov": "http://www.w3.org/ns/prov#",
            "dct": "http://purl.org/dc/terms/",
            "biolink": "https://w3id.org/biolink/vocab/",
            "ex": "https://example.org/scientific-nanopub/",
        },
        "@graph": [
            {
                "@id": f"ex:{_slug(str(n['nanopub_id']))}",
                "@type": "np:Nanopublication",
                "np:hasAssertion": n["assertion"],
                "np:hasProvenance": {
                    "evidence": n["evidence"],
                    "bibliographic": n.get("provenance") or {},
                },
                "np:hasPublicationInfo": {
                    "schema_version": "1.0",
                    "predicate_uri": CONTROLLED_PREDICATES.get(str(n["assertion"]["predicate"]).lower(), f"ex:{_slug(str(n['assertion']['predicate']))}"),
                },
            }
            for n in nanopubs
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_and_validate(
    source_index_path: Path,
    nanopubs_path: Path,
    export_dir: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    sidx = json.loads(source_index_path.read_text(encoding="utf-8"))
    raw_np = json.loads(nanopubs_path.read_text(encoding="utf-8"))
    nanopubs: List[Dict[str, Any]] = raw_np.get("nanopublications") if isinstance(raw_np, dict) else raw_np

    has_pdf = bool(sidx.get("has_pdf_pages", False))
    para_map: Dict[Tuple[str, str], str] = {}
    para_by_pid: Dict[str, str] = {}
    for p in sidx.get("paragraphs") or []:
        para_map[(str(p["source_id"]), str(p["paragraph_id"]))] = p["verbatim_text"]
        para_by_pid[str(p["paragraph_id"])] = p["verbatim_text"]

    if not nanopubs:
        errors.append("nanopublications list is empty")

    seen_sigs: Set[Tuple[str, str, str, str]] = set()
    verified_quotes = 0
    total_quotes = 0

    for i, item in enumerate(nanopubs):
        nid = str(item.get("nanopub_id") or f"np_{i+1:03d}")
        item["nanopub_id"] = nid
        a = item.get("assertion")
        ev = item.get("evidence")
        pr = item.get("provenance")

        if not isinstance(a, dict):
            errors.append(f"[{nid}] missing 'assertion' object")
            continue
        for req in ("subject", "predicate", "object", "claim_text"):
            if not str(a.get(req) or "").strip():
                errors.append(f"[{nid}] assertion missing '{req}'")

        claim_txt = str(a.get("claim_text") or "")
        # Atomicity check: flag multi-sentence paragraph dumps (>280 chars or >=3 sentences)
        sent_count = len([s for s in re.split(r"[.!?。！？]+", claim_txt) if len(s.strip()) > 10])
        if len(claim_txt) > 280 or sent_count >= 3:
            errors.append(f"[{nid}] Overbroad/non-atomic claim_text ({len(claim_txt)} chars, {sent_count} sentences); decompose into atomic assertions.")

        pred = str(a.get("predicate") or "").lower().strip()
        if pred and pred not in CONTROLLED_PREDICATES:
            warnings.append(f"[{nid}] Predicate '{pred}' outside controlled vocabulary ({sorted(CONTROLLED_PREDICATES.keys())}).")

        sig = (_norm(str(a.get("subject", ""))), pred, _norm(str(a.get("object", ""))), _norm(str(a.get("conditions", ""))))
        if sig in seen_sigs:
            warnings.append(f"[{nid}] Duplicate assertion triple detected: {sig}")
        seen_sigs.add(sig)

        # Evidence verification
        if not isinstance(ev, dict):
            errors.append(f"[{nid}] missing 'evidence' object")
        else:
            etype = str(ev.get("evidence_type") or "").strip()
            if etype not in ALLOWED_EVIDENCE_TYPES:
                warnings.append(f"[{nid}] Non-standard evidence_type '{etype}'")
            if not has_pdf and ev.get("page") is not None:
                errors.append(f"[{nid}] Fabricated PDF page={ev['page']} forbidden when has_pdf_pages=False")
            sid = str(ev.get("source_id") or "").strip()
            pid = str(ev.get("paragraph_id") or "").strip()
            quote = str(ev.get("quote") or "").strip()
            para_txt = para_map.get((sid, pid)) or para_by_pid.get(pid)
            if para_txt is None:
                errors.append(f"[{nid}] Evidence anchor (source_id='{sid}', paragraph_id='{pid}') not found in source_index.json")
            else:
                total_quotes += 1
                if len(quote) >= 6 and _norm(quote) in _norm(para_txt):
                    verified_quotes += 1
                else:
                    errors.append(f"[{nid}] Evidence quote not found verbatim in paragraph '{pid}': '{quote[:70]}'")
                if len(quote) > 500:
                    warnings.append(f"[{nid}] Evidence quote is very long ({len(quote)} chars); trim to minimal sufficient snippet.")

        # Provenance completeness
        if not isinstance(pr, dict) or not (pr.get("paper_title") or pr.get("doi")):
            errors.append(f"[{nid}] provenance must include at least paper_title or doi (or explicit 'unreported').")

    # Export machine-readable TriG & JSON-LD
    export_dir.mkdir(parents=True, exist_ok=True)
    _compile_trig(nanopubs, export_dir / "nanopublications.trig")
    _compile_jsonld(nanopubs, export_dir / "nanopublications.jsonld")

    # Validate Harbor result.json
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

    return {
        "passed": len(errors) == 0,
        "nanopublication_count": len(nanopubs),
        "verified_quotes": verified_quotes,
        "total_quotes": total_quotes,
        "quote_verification_rate": round(verified_quotes / max(1, total_quotes), 4),
        "exports": {
            "trig": str(export_dir / "nanopublications.trig"),
            "jsonld": str(export_dir / "nanopublications.jsonld"),
        },
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Nanopublications and compile TriG + JSON-LD.")
    parser.add_argument("--source-index", required=True)
    parser.add_argument("--nanopubs", required=True)
    parser.add_argument("--export-dir", required=True)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    rep = build_and_validate(
        Path(args.source_index),
        Path(args.nanopubs),
        Path(args.export_dir),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
    )
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
