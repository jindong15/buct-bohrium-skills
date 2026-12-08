#!/usr/bin/env python3
"""
polish_guard_and_diff.py (v2) — Context-efficient academic polishing inspector,
automatic sentence aligner + word-level diff generator, and deterministic
semantic-preservation auditor for Writing 02 (Academic Language Polishing).

Modes (100% Python 3.8+ stdlib):
  --mode inspect   : Scans /input/ manuscript, segments sentences, inventories
                     protected numbers/units/p-values/citations/LaTeX/refs/math,
                     acronyms (incl. first-use & duplicate-def checks), US/UK or
                     hyphenation variant drift, Chinglish/translationese & hype
                     cues, and emits compact `inspect_digest.md` + `source_audit.json`.
  --mode auto-diff : Takes `source_audit.json` + `--polished <file>` (no need to
                     manually duplicate original sentences into JSON!), auto-aligns
                     sentences via SequenceMatcher, generates word-level diffs &
                     candidate `edit_type` tags into `auto_changelog.json` and
                     `change_log.md`, AND runs full semantic-preservation audits.
  --mode verify    : Audits either `--polished <file>` OR `--bundle <json>` plus
                     `/app/output/result.json` against `/input/case.json`
                     `output_contract`, enforcing 100% numeric/citation/LaTeX/math
                     invariance, bidirectional hedge & correlation-vs-causation
                     conservation, negation retention, and glossary consistency.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


# Protected tokens
NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z0-9_])")
CITE_RE = re.compile(
    r"\\cite[a-z]*\{[^}]+\}"
    r"|\[@[A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*\]"
    r"|\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]"
    r"|\([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.?|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?,\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.?|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+))?,\s*(?:19|20)\d{2}[a-z]?)*\)"
)
STAT_SIGN_RE = re.compile(r"(?:p\s*[<>=≤≥]\s*0?\.\d+|±\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*%)", re.IGNORECASE)
REF_RE = re.compile(
    r"\\ref\{[^}]+\}|\\eqref\{[^}]+\}|\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq(?:uation)?\.?)\s*[A-Za-z]?\d+(?:[.\-]\d+)?",
    re.IGNORECASE,
)
MATH_RE = re.compile(r"\$[^$\n]{1,120}\$")
ACR_DEF_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{3,65}?)\s*\(([A-Z][A-Za-z0-9\-]{1,12})\)")

# Epistemic / Hedge conservation tiers
TIER1_TENTATIVE_RE = re.compile(
    r"\b(?:may|might|could|appear(?:s|ed)?\s+to|seem(?:s|ed)?\s+to|potentially|possibly|likely|approximately)\b|(?:可能|或许|似乎|大约)",
    re.IGNORECASE,
)
TIER2_CORR_RE = re.compile(
    r"\b(?:suggest(?:s|ed)?|indicate(?:s|ed)?|correlat(?:es?|ed)\s+with|associated\s+with|linked\s+to|consistent\s+with|tend(?:s|ed)?\s+to)\b|(?:提示|表明可能|相关|关联)",
    re.IGNORECASE,
)
TIER3_CAUSAL_STRONG_RE = re.compile(
    r"\b(?:proves?|proved|proven|conclusively\s+demonstrates?|undoubtedly|definitely|always|never\s+fails|causes?|caused|guarantees?|induces?|directly\s+triggers?|groundbreaking|revolutionary|unprecedented)\b|(?:证明|确证|必然|绝对|直接导致)",
    re.IGNORECASE,
)
NEG_RE = re.compile(
    r"\b(?:not|never|no\s+significant|no\s+obvious|no\s+detectable|cannot|can't|without|neither|nor|fail(?:s|ed)?\s+to|unable\s+to|lack(?:s|ed)?|none\s+of|rarely|hardly)\b|(?:并未|并不|未|无法|未能|没有显著|无明显|不具有|缺乏)",
    re.IGNORECASE,
)

# Academic register, hype, contraction, and Chinglish / translationese detectors
HYPE_INFORMAL_RE = re.compile(
    r"\b(?:very|really|huge|amazing|awesome|groundbreaking|revolutionary|unprecedented|obviously|clearly\s+proves|best\s+ever|a\s+lot\s+of|lots\s+of|get\s+better|don't|can't|won't|isn't|aren't|didn't)\b",
    re.IGNORECASE,
)
CHINGLISH_PATTERNS = [
    (re.compile(r"\bwith\s+the\s+rapid\s+development\s+of\b", re.IGNORECASE), "Cliche opening 'with the rapid development of' -> tighten to domain-specific motivation"),
    (re.compile(r"\bmore\s+and\s+more\b", re.IGNORECASE), "Informal 'more and more' -> 'increasingly' or 'a growing number of'"),
    (re.compile(r"\bdo\s+(?:an?\s+)?experiments?\b", re.IGNORECASE), "Non-idiomatic 'do experiments' -> 'conduct/perform experiments'"),
    (re.compile(r"\bmake\s+(?:a\s+)?(?:great\s+)?contribution\b", re.IGNORECASE), "Wordy 'make a contribution' -> 'contribute'"),
    (re.compile(r"\bhas\s+attracted\s+(?:wide|extensive|much|great)\s+attention\b", re.IGNORECASE), "Overused translationese 'attracted wide attention' -> state specific research significance"),
    (re.compile(r"\bplay(?:s|ed)?\s+an?\s+(?:important|crucial|key|vital)\s+role\s+in\b", re.IGNORECASE), "Generic 'play an important role in' -> use precise functional verb if possible"),
    (re.compile(r"\bit\s+can\s+be\s+seen\s+(?:from|that)\b", re.IGNORECASE), "Wordy 'it can be seen from' -> 'Fig. X shows' or 'as shown in Fig. X'"),
    (re.compile(r"\bthere\s+(?:are|is)\s+many\s+research(?:es)?\b", re.IGNORECASE), "Uncountable noun error 'many researches' -> 'numerous studies'"),
    (re.compile(r"\bobvious(?:ly)?\b", re.IGNORECASE), "Informal/subjective 'obvious(ly)' -> 'pronounced', 'marked', or 'detectable'"),
    (re.compile(r"\baccording\s+to\s+the\s+above\b", re.IGNORECASE), "Literal translation 'according to the above' -> 'based on these findings'"),
    (re.compile(r"\bat\s+the\s+same\s+time\b", re.IGNORECASE), "Wordy connector 'at the same time' -> 'simultaneously' or 'furthermore'"),
]

ZH_COLLOQUIAL_PATTERNS = [
    (re.compile(r"做了实验"), "Colloquial '做了实验' -> '开展了实验研究' or '进行了实验测定'"),
    (re.compile(r"非常明显|很明显"), "Colloquial '非常明显/很明显' -> '显著' or '具有统计学意义的差异'"),
    (re.compile(r"大大提高|大大降低"), "Informal '大大提高/降低' -> '显著提升/降低' with exact magnitude"),
    (re.compile(r"很多研究|许多研究"), "Vague '很多/许多研究' -> '已有大量研究' or '多项研究表明'"),
    (re.compile(r"众所周知|显而易见"), "Subjective filler '众所周知/显而易见' -> state specific mechanism or cite evidence"),
    (re.compile(r"一般来说"), "Colloquial '一般来说' -> '通常情况下' or specify scope/condition"),
    (re.compile(r"比较好|很好"), "Imprecise '比较好/很好' -> '表现优异' or state quantitative comparison"),
]

US_UK_PAIRS = [
    ("behavior", "behaviour"), ("analyze", "analyse"), ("analyzed", "analysed"),
    ("optimize", "optimise"), ("characterize", "characterise"), ("color", "colour"),
    ("favor", "favour"), ("modeling", "modelling"), ("labeling", "labelling"),
    ("center", "centre"), ("fiber", "fibre"), ("catalyzed", "catalysed"),
]


def _split_sentences(text: str) -> List[str]:
    out: List[str] = []
    for para in re.split(r"\r?\n\s*\r?\n", text.strip()):
        p = para.strip()
        if not p:
            continue
        # Keep markdown headings as standalone units
        if re.match(r"^#{1,6}\s+", p):
            for ln in p.splitlines():
                if ln.strip():
                    out.append(ln.strip())
            continue
        parts = re.split(
            r"(?<!\bFig\.)(?<!\bTab\.)(?<!\bEq\.)(?<!\bRef\.)(?<!\bDr\.)(?<!\bProf\.)(?<!\bvs\.)(?<!\bal\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?。！？])\s+",
            p,
        )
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
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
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


def _detect_spelling_and_hyphen_drift(text: str) -> List[str]:
    issues: List[str] = []
    low = text.lower()
    us_hits = [u for u, k in US_UK_PAIRS if re.search(rf"\b{u}\b", low)]
    uk_hits = [k for u, k in US_UK_PAIRS if re.search(rf"\b{k}\b", low)]
    if us_hits and uk_hits:
        issues.append(f"Mixed US/UK spelling detected: US={us_hits} vs UK={uk_hits}")

    # Detect hyphenated vs fused variants (e.g., photo-thermal vs photothermal)
    hyph_words = set(re.findall(r"\b[a-z]{3,}-[a-z]{3,}\b", low))
    for hw in sorted(hyph_words):
        fused = hw.replace("-", "")
        spaced = hw.replace("-", " ")
        if re.search(rf"\b{re.escape(fused)}\b", low):
            issues.append(f"Inconsistent hyphenation: '{hw}' vs '{fused}'")
        elif re.search(rf"\b{re.escape(spaced)}\b", low):
            issues.append(f"Inconsistent hyphenation: '{hw}' vs '{spaced}'")
    return issues


def _audit_acronyms(text: str) -> Tuple[Dict[str, str], List[str]]:
    acronyms: Dict[str, str] = {}
    issues: List[str] = []
    first_def_pos: Dict[str, int] = {}
    for m in ACR_DEF_RE.finditer(text):
        full = re.sub(r"\s+", " ", m.group(1)).strip()
        acr = m.group(2).strip()
        if not (2 <= len(full.split()) <= 8):
            continue
        if acr in acronyms:
            issues.append(f"Acronym '{acr}' defined more than once ('{acronyms[acr]}' vs '{full}')")
        else:
            acronyms[acr] = full
            first_def_pos[acr] = m.start()
    for acr, dpos in first_def_pos.items():
        first_use = re.search(rf"\b{re.escape(acr)}\b", text)
        if first_use and first_use.start() < dpos:
            issues.append(f"Acronym '{acr}' used before its first definition.")
    return acronyms, issues


def _word_diff(orig: str, rev: str) -> str:
    a = orig.split()
    b = rev.split()
    sm = difflib.SequenceMatcher(None, a, b)
    out: List[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.extend(a[i1:i2])
        elif tag == "delete":
            out.append(f"[-{' '.join(a[i1:i2])}-]")
        elif tag == "insert":
            out.append(f"[+{' '.join(b[j1:j2])}+]")
        elif tag == "replace":
            out.append(f"[-{' '.join(a[i1:i2])}-] [+{' '.join(b[j1:j2])}+]")
    return " ".join(out)


def _infer_edit_type(orig: str, rev: str) -> str:
    if orig.strip() == rev.strip():
        return "unchanged"
    for pat, _ in CHINGLISH_PATTERNS:
        if pat.search(orig) and not pat.search(rev):
            return "chinglish_fix"
    if HYPE_INFORMAL_RE.search(orig) and not HYPE_INFORMAL_RE.search(rev):
        return "register"
    if len(rev.split()) <= len(orig.split()) * 0.80:
        return "conciseness"
    return "grammar_and_style"


def _align_sentences(orig_sents: List[str], pol_sents: List[str]) -> List[Tuple[str, str]]:
    """
    Align original and polished sentences cleanly:
    - Exact 1-to-1 if counts match
    - Otherwise greedy SequenceMatcher alignment preserving order (handles sentence splits/merges)
    """
    if len(orig_sents) == len(pol_sents):
        return list(zip(orig_sents, pol_sents))

    pairs: List[Tuple[str, str]] = []
    # Align normalized lowercase sequences via SequenceMatcher over coarse similarity
    used_p = 0
    n_o, n_p = len(orig_sents), len(pol_sents)
    for i, os in enumerate(orig_sents):
        if used_p >= n_p:
            pairs.append((os, ""))
            continue
        best_j = used_p
        best_r = difflib.SequenceMatcher(None, os.lower(), pol_sents[used_p].lower()).ratio()
        # Look ahead at most 2 sentences for split/insertions
        for j in range(used_p + 1, min(n_p, used_p + 3)):
            r = difflib.SequenceMatcher(None, os.lower(), pol_sents[j].lower()).ratio()
            if r > best_r + 0.12:
                best_r = r
                best_j = j
        # Check if 1 original sentence was split into 2 polished sentences
        if best_j == used_p and used_p + 1 < n_p and (n_p - used_p) > (n_o - i):
            combined = pol_sents[used_p] + " " + pol_sents[used_p + 1]
            r_comb = difflib.SequenceMatcher(None, os.lower(), combined.lower()).ratio()
            if r_comb > best_r + 0.05:
                pairs.append((os, combined))
                used_p += 2
                continue
        pairs.append((os, pol_sents[best_j]))
        used_p = best_j + 1
    if used_p < n_p:
        extra = " ".join(pol_sents[used_p:])
        if pairs:
            pairs[-1] = (pairs[-1][0], (pairs[-1][1] + " " + extra).strip())
        else:
            pairs.append(("", extra))
    return pairs


def _check_sentence_pair(sid: str, orig: str, rev: str, errors: List[str], warnings: List[str]) -> None:
    # 1. Hedge strengthening / correlation-to-causation drift (HARD ERROR)
    has_weak = bool(TIER1_TENTATIVE_RE.search(orig) or TIER2_CORR_RE.search(orig))
    orig_strong = bool(TIER3_CAUSAL_STRONG_RE.search(orig))
    rev_strong = bool(TIER3_CAUSAL_STRONG_RE.search(rev))
    if has_weak and not orig_strong and rev_strong:
        errors.append(
            f"[{sid}] Hedge/causality violation: tentative or correlational original strengthened to causal/definitive wording."
        )
    # 2. Silent downward weakening of strong/empirical claim (WARNING)
    if orig_strong and not has_weak and TIER1_TENTATIVE_RE.search(rev) and not rev_strong:
        warnings.append(f"[{sid}] Possible silent weakening: definitive original softened to tentative hedge; verify author intent.")
    # 3. Negation loss (HARD ERROR)
    if NEG_RE.search(orig) and not NEG_RE.search(rev):
        errors.append(f"[{sid}] Negation loss: original contains negation cue absent in revised.")
    # 4. Hype / informal wording introduced (WARNING)
    if HYPE_INFORMAL_RE.search(rev) and not HYPE_INFORMAL_RE.search(orig):
        warnings.append(f"[{sid}] Promotional or informal phrasing introduced in revised text.")


def run_inspect(input_dir: Path, out_path: Path) -> Dict[str, Any]:
    text, used_files, case_data = _load_source_text(input_dir)
    sentences = _split_sentences(text)
    acronyms, acr_issues = _audit_acronyms(text)
    style_drift = _detect_spelling_and_hyphen_drift(text)
    contract_keys = sorted(_extract_contract_keys(case_data))

    chinglish_hits: List[Dict[str, Any]] = []
    zh_colloquial_hits: List[Dict[str, Any]] = []
    for idx, s in enumerate(sentences, start=1):
        for pat, advice in CHINGLISH_PATTERNS:
            m = pat.search(s)
            if m:
                chinglish_hits.append({"sentence_id": f"S{idx:03d}", "matched": m.group(0), "advice": advice})
        for pat, advice in ZH_COLLOQUIAL_PATTERNS:
            m = pat.search(s)
            if m:
                zh_colloquial_hits.append({"sentence_id": f"S{idx:03d}", "matched": m.group(0), "advice": advice})

    hype_hits = sorted(set(m.group(0).lower() for m in HYPE_INFORMAL_RE.finditer(text)))
    protected_stats = sorted({re.sub(r"\s+", "", m.group(0).lower()) for m in STAT_SIGN_RE.finditer(text)})

    payload = {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "contract_keys_hint": contract_keys,
        "source_files": used_files,
        "char_count": len(text),
        "sentence_count": len(sentences),
        "protected_numbers": sorted(set(NUM_RE.findall(text))),
        "protected_citations": sorted(set(CITE_RE.findall(text))),
        "protected_refs": sorted(set(REF_RE.findall(text))),
        "protected_math": sorted(set(MATH_RE.findall(text))),
        "protected_stats": protected_stats,
        "acronyms": acronyms,
        "acronym_issues": acr_issues,
        "spelling_and_hyphen_drift": style_drift,
        "hype_or_informal_hits": hype_hits,
        "chinglish_hits": chinglish_hits,
        "zh_colloquial_hits": zh_colloquial_hits,
        "sentences": [{"sentence_id": f"S{i:03d}", "text": s} for i, s in enumerate(sentences, start=1)],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact context-saving digest
    digest_path = out_path.parent / "inspect_digest.md"
    d_lines = [
        "# Manuscript Polishing Inspection Digest",
        f"- **Case ID**: `{payload['case_id']}` | **Files**: `{used_files}` | **Sentences**: {len(sentences)} ({len(text)} chars)",
        f"- **Output contract keys**: `{contract_keys}`",
        f"- **Protected counts**: numbers={len(payload['protected_numbers'])}, stats={len(protected_stats)}, citations={len(payload['protected_citations'])}, fig/tab/eq refs={len(payload['protected_refs'])}, inline math={len(payload['protected_math'])}",
        f"- **Acronyms**: {acronyms or '{}'}",
    ]
    if acr_issues or style_drift:
        d_lines.append("\n## Terminology / Consistency Warnings")
        for x in acr_issues + style_drift:
            d_lines.append(f"- {x}")
    if hype_hits or chinglish_hits or zh_colloquial_hits:
        d_lines.append("\n## Flagged Register / Chinglish Issues to Polish")
        if hype_hits:
            d_lines.append(f"- Hype/informal tokens: {hype_hits}")
        for ch in (chinglish_hits + zh_colloquial_hits)[:25]:
            d_lines.append(f"- `{ch['sentence_id']}` (`{ch['matched']}`): {ch['advice']}")
    digest_path.write_text("\n".join(d_lines) + "\n", encoding="utf-8")

    return {
        "sentence_count": len(sentences),
        "protected_numbers": len(payload["protected_numbers"]),
        "protected_stats": len(protected_stats),
        "protected_citations": len(payload["protected_citations"]),
        "acronyms": len(acronyms),
        "chinglish_hits": len(chinglish_hits),
        "zh_colloquial_hits": len(zh_colloquial_hits),
        "style_drift_warnings": len(style_drift) + len(acr_issues),
        "digest_path": str(digest_path),
    }


def _audit_polished_core(
    src: Dict[str, Any],
    polished: str,
    changelog: List[Dict[str, Any]],
    glossary: List[Dict[str, Any]],
    result_path: Optional[Path],
    case_path: Optional[Path],
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not polished.strip():
        errors.append("Polished text is empty.")

    # 1. Global protected token invariance
    pol_nums = set(NUM_RE.findall(polished))
    pol_cites = set(CITE_RE.findall(polished))
    pol_refs = set(REF_RE.findall(polished))
    pol_math = set(MATH_RE.findall(polished))
    pol_stats = {re.sub(r"\s+", "", m.group(0).lower()) for m in STAT_SIGN_RE.finditer(polished)}

    missing_nums = sorted(n for n in (src.get("protected_numbers") or []) if n not in pol_nums)
    added_nums = sorted(n for n in pol_nums if n not in set(src.get("protected_numbers") or []))
    missing_cites = sorted(c for c in (src.get("protected_citations") or []) if c not in pol_cites)
    missing_refs = sorted(r for r in (src.get("protected_refs") or []) if r not in pol_refs)
    missing_math = sorted(m for m in (src.get("protected_math") or []) if m not in pol_math)
    missing_stats = sorted(s for s in (src.get("protected_stats") or []) if s not in pol_stats)

    if missing_nums:
        errors.append(f"Altered or dropped numeric literal(s): {missing_nums}")
    if added_nums:
        warnings.append(f"New numeric literal(s) not present in source (verify no hallucinated data): {added_nums[:12]}")
    if missing_cites:
        errors.append(f"Altered or dropped citation marker(s): {missing_cites}")
    if missing_refs:
        errors.append(f"Altered or dropped Figure/Table/Eq reference(s): {missing_refs}")
    if missing_math:
        errors.append(f"Altered or dropped inline math expression(s): {missing_math}")
    if missing_stats:
        errors.append(f"Altered or dropped statistical/uncertainty marker(s): {missing_stats}")

    # 2. Sentence-level semantic conservation
    if not isinstance(changelog, list) or not changelog:
        errors.append("Missing non-empty sentence-level 'change_log'.")
    else:
        for i, item in enumerate(changelog):
            sid = item.get("sentence_id") or f"S{i+1:03d}"
            orig = str(item.get("original") or "")
            rev = str(item.get("revised") or "")
            if not orig and not rev:
                errors.append(f"[{sid}] change_log item missing 'original' and 'revised'")
                continue
            if orig.strip() != rev.strip():
                if not item.get("edit_type") or not item.get("rationale"):
                    warnings.append(f"[{sid}] modified sentence missing explicit 'edit_type' or 'rationale'")
            _check_sentence_pair(sid, orig, rev, errors, warnings)

    # 3. Glossary + acronym + US/UK spelling drift in polished output
    for g in glossary:
        pref = str(g.get("preferred") or g.get("target_term") or "").strip()
        for bad_var in (g.get("avoid_variants") or []):
            bv = str(bad_var).strip()
            if bv and bv != pref and re.search(rf"\b{re.escape(bv)}\b", polished):
                errors.append(f"Glossary violation: deprecated variant '{bv}' remains in polished text (expected '{pref}').")

    _, pol_acr_issues = _audit_acronyms(polished)
    for ai in pol_acr_issues:
        warnings.append(f"Polished acronym check: {ai}")
    for sd in _detect_spelling_and_hyphen_drift(polished):
        warnings.append(f"Polished consistency check: {sd}")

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

    return {
        "passed": len(errors) == 0,
        "change_log_entries": len(changelog),
        "modified_sentences": sum(1 for c in changelog if (c.get("original") or "").strip() != (c.get("revised") or "").strip()),
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def run_auto_diff(
    source_audit_path: Path,
    polished_path: Path,
    glossary_path: Optional[Path],
    out_changelog: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_report: Path,
) -> Dict[str, Any]:
    src = json.loads(source_audit_path.read_text(encoding="utf-8"))
    polished = polished_path.read_text(encoding="utf-8", errors="replace").strip()
    glossary: List[Dict[str, Any]] = []
    if glossary_path and glossary_path.is_file():
        g_raw = json.loads(glossary_path.read_text(encoding="utf-8"))
        glossary = g_raw if isinstance(g_raw, list) else (g_raw.get("glossary") or [])

    orig_sents = [s["text"] for s in (src.get("sentences") or [])]
    pol_sents = _split_sentences(polished)
    aligned = _align_sentences(orig_sents, pol_sents)

    changelog: List[Dict[str, Any]] = []
    md_rows = ["| ID | Edit Type | Original | Revised | Word Diff |", "|---|---|---|---|---|"]
    for idx, (orig, rev) in enumerate(aligned, start=1):
        sid = f"S{idx:03d}"
        etype = _infer_edit_type(orig, rev)
        wdiff = _word_diff(orig, rev) if orig.strip() != rev.strip() else "(unchanged)"
        changelog.append({
            "sentence_id": sid,
            "original": orig,
            "revised": rev,
            "word_diff": wdiff,
            "edit_type": etype,
            "rationale": "Unchanged." if etype == "unchanged" else f"Auto-detected {etype}; refine rationale as needed.",
            "requires_author_confirmation": False,
        })
        if etype != "unchanged":
            esc = lambda s: s.replace("|", "\\|").replace("\n", " ")
            md_rows.append(f"| {sid} | {etype} | {esc(orig)} | {esc(rev)} | {esc(wdiff)} |")

    out_changelog.parent.mkdir(parents=True, exist_ok=True)
    out_changelog.write_text(json.dumps(changelog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_changelog.parent / "change_log.md").write_text("\n".join(md_rows) + "\n", encoding="utf-8")

    rep = _audit_polished_core(src, polished, changelog, glossary, result_path, case_path)
    rep["requires_author_confirmation_count"] = sum(1 for c in changelog if c.get("requires_author_confirmation"))
    rep["auto_changelog_path"] = str(out_changelog)
    rep["change_log_md_path"] = str(out_changelog.parent / "change_log.md")
    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_report.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def run_verify(
    source_audit_path: Path,
    bundle_path: Optional[Path],
    polished_path: Optional[Path],
    result_path: Optional[Path],
    case_path: Optional[Path],
    out_path: Optional[Path],
) -> Dict[str, Any]:
    src = json.loads(source_audit_path.read_text(encoding="utf-8"))
    if bundle_path and bundle_path.is_file():
        bnd = json.loads(bundle_path.read_text(encoding="utf-8"))
        polished = str(bnd.get("polished_text") or "")
        if not polished and polished_path and polished_path.is_file():
            polished = polished_path.read_text(encoding="utf-8", errors="replace")
        changelog = bnd.get("change_log") or []
        glossary = bnd.get("glossary") or []
    elif polished_path and polished_path.is_file():
        polished = polished_path.read_text(encoding="utf-8", errors="replace")
        orig_sents = [s["text"] for s in (src.get("sentences") or [])]
        pol_sents = _split_sentences(polished)
        changelog = [
            {
                "sentence_id": f"S{i:03d}",
                "original": o,
                "revised": r,
                "edit_type": _infer_edit_type(o, r),
                "rationale": "Auto-aligned check.",
            }
            for i, (o, r) in enumerate(_align_sentences(orig_sents, pol_sents), start=1)
        ]
        glossary = []
    else:
        return {"passed": False, "error_count": 1, "errors": ["Must provide either --bundle or --polished"]}

    rep = _audit_polished_core(src, polished, changelog, glossary, result_path, case_path)
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect, auto-diff, and verify academic language polishing (v2).")
    parser.add_argument("--mode", required=True, choices=["inspect", "auto-diff", "verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--source-audit", default=None)
    parser.add_argument("--polished", default=None)
    parser.add_argument("--glossary", default=None)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--out-changelog", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.mode == "inspect":
        res = run_inspect(Path(args.input_dir), Path(args.out))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.mode == "auto-diff":
        rep = run_auto_diff(
            Path(args.source_audit),
            Path(args.polished),
            Path(args.glossary) if args.glossary else None,
            Path(args.out_changelog or (Path(args.out).parent / "auto_changelog.json")),
            Path(args.result) if args.result else None,
            Path(args.case) if args.case else None,
            Path(args.out),
        )
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] else 1
    rep = run_verify(
        Path(args.source_audit),
        Path(args.bundle) if args.bundle else None,
        Path(args.polished) if args.polished else None,
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
