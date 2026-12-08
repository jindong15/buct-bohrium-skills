#!/usr/bin/env python3
"""
ref_manager.py (v2) — Universal academic bibliography & citation management engine for Writing 04.

Capabilities (100% Python 3.8+ stdlib, zero external dependencies):
1. Multi-format library parsing:
   - BibTeX (.bib) with balanced-brace field parser
   - RIS (.ris)
   - EndNote Tagged (.enw / .txt with %0/%A/%T/%J/%D/%V/%N/%P/%R)
   - CNKI / NoteExpress / RefWorks Tagged (RT/A1/T1/JF/YR/VO/IS/OP/DO)
   - JSON / CSL-JSON (.json)
   - Numbered plaintext bibliographies ([1] ... / 1. ...) in standalone .txt/.md OR
     extracted from a manuscript's References / 参考文献 section.
2. Explainable deduplication & integrity audit:
   - Exact normalized DOI match
   - Identical OR high-similarity fuzzy normalized title (SequenceMatcher >= 0.90) with
     first-author/author-overlap guard (prefers published peer-reviewed record over preprint,
     fills missing fields from merged record, logs alias keys & rationale)
   - Explicit non-merge protection (same first author + same year + distinct titles)
   - Near-duplicate / bilingual candidate flagging (same year + pages/volume or author overlap)
   - DOI syntax check, implausible year check, missing metadata report (never fabricates)
3. Bidirectional body <-> bibliography synchronization & renumbering:
   - Supports Pandoc [@key1; @key2], LaTeX \cite{key1,key2}, existing sequential numeric
     [1], [2, 5], [3-6], [1–3], ^[1,2] (mapped via original ref number), and Author-Year
     (Smith et al., 2020; Chen & Wu, 2021) — even mixed in the same manuscript!
   - Renumbers contiguously in first-appearance order across body, captions, and appendices.
   - Detects orphan keys, out-of-range numbers, ambiguous author-year cites, and uncited entries.
4. Deterministic formatting:
   - GB/T 7714-2015 (Chinese '等' vs English 'et al.', [J]/[C]/[M]/[D]/[R]/[S]/[P]/[EB/OL])
   - APA 7th (up to 20 authors rule, proper in-text 'et al.' / '&', a/b year disambiguation)
   - IEEE / Nature numeric styles
   - Clean BibTeX export
5. Compact context digest (library_digest.md) + Harbor output_contract verification.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


PREPRINT_HINTS = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "preprint", "research square")
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:a-z0-9]+$", re.IGNORECASE)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _has_cjk(s: str) -> bool:
    return bool(CJK_RE.search(s or ""))


def _norm_title(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (s or "").lower().strip())


def _norm_doi(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi\s*[:：]\s*", "", s)
    return s.strip().rstrip(".,;)")


def _author_surname(author: str) -> str:
    a = (author or "").strip()
    if not a:
        return ""
    if _has_cjk(a):
        return re.sub(r"\s+", "", a)
    if "," in a:
        return re.sub(r"[^a-z0-9\-]", "", a.split(",")[0].strip().lower())
    parts = a.split()
    return re.sub(r"[^a-z0-9\-]", "", parts[-1].lower()) if parts else a.lower()


def _first_author_surname(authors: List[str]) -> str:
    return _author_surname(authors[0]) if authors else ""


def _surname_set(authors: List[str]) -> Set[str]:
    return {s for s in (_author_surname(a) for a in (authors or [])) if s}


def _slug_key(authors: List[str], year: str, title: str, fallback: str) -> str:
    fa = re.sub(r"[^a-z0-9]", "", _first_author_surname(authors))
    yr = re.search(r"\d{4}", year or "")
    y = yr.group(0) if yr else ""
    tw = re.findall(r"[a-z]{3,}", (title or "").lower())
    w = tw[0] if tw else ""
    if fa and y:
        return f"{fa}{y}{w}"
    return fallback


def _new_entry(
    key: str,
    source_file: str,
    entry_type: str = "article",
    orig_num: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "key": key,
        "entry_type": entry_type,
        "title": "",
        "authors": [],
        "year": "",
        "venue": "",
        "volume": "",
        "number": "",
        "pages": "",
        "doi": "",
        "url": "",
        "doc_type_marker": "",
        "source_file": source_file,
        "orig_numbers": [orig_num] if orig_num is not None else [],
        "merged_keys": [],
    }


# ---------------------------------------------------------------------------
# Multi-Format Parsers
# ---------------------------------------------------------------------------

def _parse_bibtex(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    i = 0
    n = len(text)
    while i < n:
        at = text.find("@", i)
        if at == -1:
            break
        m = re.match(r"@([A-Za-z]+)\s*([{(])", text[at:])
        if not m:
            i = at + 1
            continue
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        start = at + m.end()
        depth = 1
        j = start
        while j < n and depth > 0:
            ch = text[j]
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
            j += 1
        raw_body = text[start : j - 1]
        i = j
        if etype in ("comment", "preamble", "string"):
            continue
        comma = raw_body.find(",")
        if comma == -1:
            continue
        key = raw_body[:comma].strip()
        body = raw_body[comma + 1 :]

        # Parse key = value pairs with balanced braces or quotes
        fields: Dict[str, str] = {}
        pos = 0
        blen = len(body)
        while pos < blen:
            fm = re.search(r"([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*", body[pos:])
            if not fm:
                break
            fk = fm.group(1).lower()
            vpos = pos + fm.end()
            while vpos < blen and body[vpos].isspace():
                vpos += 1
            if vpos >= blen:
                break
            if body[vpos] == "{":
                d = 1
                k = vpos + 1
                while k < blen and d > 0:
                    if body[k] == "{":
                        d += 1
                    elif body[k] == "}":
                        d -= 1
                    k += 1
                val = body[vpos + 1 : k - 1]
                pos = k
            elif body[vpos] == '"':
                k = vpos + 1
                while k < blen and not (body[k] == '"' and body[k - 1] != "\\"):
                    k += 1
                val = body[vpos + 1 : k]
                pos = k + 1
            else:
                k = vpos
                while k < blen and body[k] not in ",\r\n":
                    k += 1
                val = body[vpos:k]
                pos = k + 1
            val = re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()
            fields[fk] = val

        raw_auth = fields.get("author") or fields.get("editor") or ""
        authors = [a.strip() for a in re.split(r"\s+and\s+|;|；", raw_auth) if a.strip()]
        e = _new_entry(key=key, source_file=source_file, entry_type=etype)
        e["title"] = fields.get("title", "")
        e["authors"] = authors
        ym = re.search(r"\d{4}", fields.get("year", ""))
        e["year"] = ym.group(0) if ym else fields.get("year", "")
        e["venue"] = fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or fields.get("howpublished") or ""
        e["volume"] = fields.get("volume", "")
        e["number"] = fields.get("number") or fields.get("issue") or ""
        e["pages"] = fields.get("pages", "").replace("--", "-")
        e["doi"] = _norm_doi(fields.get("doi", ""))
        e["url"] = fields.get("url", "")
        entries.append(e)
    return entries


def _parse_ris(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    idx = 0
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            idx += 1
            etype = {
                "JOUR": "article", "EJOUR": "article",
                "CONF": "inproceedings", "CPAPER": "inproceedings",
                "BOOK": "book", "CHAP": "incollection",
                "THES": "phdthesis", "RPRT": "techreport",
                "PAT": "patent", "STD": "standard", "ELEC": "online",
            }.get(val.upper(), "misc")
            cur = _new_entry(key=f"ris_{idx:03d}", source_file=source_file, entry_type=etype, orig_num=idx)
        elif tag == "ER":
            if cur and (cur["title"] or cur["doi"]):
                entries.append(cur)
            cur = None
        elif cur is not None:
            if tag in ("AU", "A1"):
                cur["authors"].append(val)
            elif tag in ("TI", "T1"):
                cur["title"] = (cur["title"] + " " + val).strip() if cur["title"] else val
            elif tag in ("PY", "Y1", "DA"):
                ym = re.search(r"\d{4}", val)
                if ym and not cur["year"]:
                    cur["year"] = ym.group(0)
            elif tag in ("JO", "JF", "T2", "JA"):
                if not cur["venue"]:
                    cur["venue"] = val
            elif tag == "VL":
                cur["volume"] = val
            elif tag == "IS":
                cur["number"] = val
            elif tag == "SP":
                cur["pages"] = val
            elif tag == "EP":
                cur["pages"] = f"{cur['pages']}-{val}" if cur["pages"] else val
            elif tag == "DO":
                cur["doi"] = _norm_doi(val)
            elif tag == "UR":
                cur["url"] = val
    if cur and (cur["title"] or cur["doi"]):
        entries.append(cur)
    return entries


def _parse_endnote_tagged(text: str, source_file: str) -> List[Dict[str, Any]]:
    """Parse EndNote Refer / Tagged (.enw) records (%0, %A, %T, %J, %D, %V, %N, %P, %R, %U)."""
    entries: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    idx = 0
    for line in text.splitlines():
        s = line.strip()
        if not s:
            if cur and (cur["title"] or cur["doi"]):
                entries.append(cur)
                cur = None
            continue
        m = re.match(r"^%([A-Za-z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "0":
            if cur and (cur["title"] or cur["doi"]):
                entries.append(cur)
            idx += 1
            lv = val.lower()
            etype = "article" if "journal" in lv else ("inproceedings" if "conference" in lv else ("book" if "book" in lv else ("phdthesis" if "thesis" in lv else "misc")))
            cur = _new_entry(key=f"enw_{idx:03d}", source_file=source_file, entry_type=etype, orig_num=idx)
            continue
        if cur is None:
            idx += 1
            cur = _new_entry(key=f"enw_{idx:03d}", source_file=source_file, orig_num=idx)
        if tag == "A":
            cur["authors"].append(val)
        elif tag == "T":
            cur["title"] = val
        elif tag in ("J", "B"):
            if not cur["venue"]:
                cur["venue"] = val
        elif tag == "D":
            ym = re.search(r"\d{4}", val)
            if ym:
                cur["year"] = ym.group(0)
        elif tag == "V":
            cur["volume"] = val
        elif tag == "N":
            cur["number"] = val
        elif tag == "P":
            cur["pages"] = val.replace("--", "-")
        elif tag == "R":
            cur["doi"] = _norm_doi(val)
        elif tag == "U":
            cur["url"] = val
    if cur and (cur["title"] or cur["doi"]):
        entries.append(cur)
    return entries


def _parse_cnki_refworks(text: str, source_file: str) -> List[Dict[str, Any]]:
    """Parse CNKI / NoteExpress / RefWorks tagged export (RT/A1/T1/JF/YR/VO/IS/OP/DO)."""
    entries: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    idx = 0
    for line in text.splitlines():
        s = line.strip()
        if not s:
            if cur and (cur["title"] or cur["doi"]):
                entries.append(cur)
                cur = None
            continue
        m = re.match(r"^([A-Z][A-Z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "RT":
            if cur and (cur["title"] or cur["doi"]):
                entries.append(cur)
            idx += 1
            lv = val.lower()
            etype = "article" if ("journal" in lv or "期刊" in lv) else ("inproceedings" if ("conference" in lv or "会议" in lv) else ("phdthesis" if ("thesis" in lv or "学位" in lv) else "misc"))
            cur = _new_entry(key=f"cnki_{idx:03d}", source_file=source_file, entry_type=etype, orig_num=idx)
            continue
        if cur is None:
            continue
        if tag in ("A1", "AU"):
            for a in re.split(r"[;；]", val):
                if a.strip():
                    cur["authors"].append(a.strip())
        elif tag == "T1":
            cur["title"] = val
        elif tag in ("JF", "JO", "T2"):
            if not cur["venue"]:
                cur["venue"] = val
        elif tag == "YR":
            ym = re.search(r"\d{4}", val)
            if ym:
                cur["year"] = ym.group(0)
        elif tag == "VO":
            cur["volume"] = val
        elif tag == "IS":
            cur["number"] = val
        elif tag in ("OP", "SP"):
            cur["pages"] = val
        elif tag == "EP":
            cur["pages"] = f"{cur['pages']}-{val}" if cur["pages"] else val
        elif tag in ("DO", "DOI"):
            cur["doi"] = _norm_doi(val)
        elif tag in ("LK", "UR"):
            cur["url"] = val
    if cur and (cur["title"] or cur["doi"]):
        entries.append(cur)
    return entries


def _parse_plaintext_ref_line(line: str, orig_num: int, source_file: str) -> Optional[Dict[str, Any]]:
    """Heuristic parser for a single numbered GB/T 7714, APA, IEEE, or Nature reference line."""
    body = re.sub(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s*", "", line).strip()
    if len(body) < 15:
        return None

    e = _new_entry(key=f"ref_{orig_num:03d}", source_file=source_file, orig_num=orig_num)

    # Extract DOI and URL first
    dm = re.search(r"(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]\s*)(10\.\d{4,9}/[^\s,;]+)", body, re.IGNORECASE)
    if dm:
        e["doi"] = _norm_doi(dm.group(1))
        body_nodoi = body[: dm.start()].strip().rstrip(".")
    else:
        dm2 = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", body)
        if dm2:
            e["doi"] = _norm_doi(dm2.group(1))
            body_nodoi = body[: dm2.start()].strip().rstrip(".")
        else:
            body_nodoi = body

    um = re.search(r"(https?://\S+)", body_nodoi)
    if um and "doi.org" not in um.group(1).lower():
        e["url"] = um.group(1).rstrip(".,;)")

    # Detect GB/T 7714 document type marker [J], [C], [M], [D], [R], [S], [P], [EB/OL], [J/OL]
    tag_m = re.search(r"\[([A-Z]{1,2}(?:/[A-Z]{2})?)\]", body_nodoi)
    if tag_m:
        marker = tag_m.group(1).upper()
        e["doc_type_marker"] = marker
        e["entry_type"] = {
            "J": "article", "J/OL": "article", "C": "inproceedings", "C/OL": "inproceedings",
            "M": "book", "D": "phdthesis", "R": "techreport", "S": "standard", "P": "patent",
            "EB/OL": "online",
        }.get(marker, "article")
        left = body_nodoi[: tag_m.start()].strip()
        right = body_nodoi[tag_m.end() :].lstrip(".。 ").strip()
        # Split left into authors . title (preserving 'Surname, I.' initials and 'et al.')
        et_m = re.search(r"(?:,?\s*(?:et\s+al\.?|等))[.。]?\s+", left, re.IGNORECASE)
        if et_m:
            auth_raw = left[: et_m.start()].strip()
            e["title"] = left[et_m.end() :].strip()
        else:
            sep = re.search(r"[.。]\s+(?=(?:[A-Z][a-z]{2,}|[A-Z]{2,}\b|[\u4e00-\u9fff]|[\"“]))", left)
            if sep:
                auth_raw = left[: sep.start()].strip()
                e["title"] = left[sep.end() :].strip()
            else:
                auth_raw = ""
                e["title"] = left
        if auth_raw:
            auth_clean = re.sub(r",?\s*(?:et\s+al\.?|等)\s*$", "", auth_raw, flags=re.IGNORECASE)
            if re.search(r"[A-Za-z\-]+,\s*[A-Z]\.", auth_clean):
                e["authors"] = [a.strip() for a in re.split(r"(?<=\.)\s*,\s*|\s*;\s*", auth_clean) if a.strip()]
            else:
                e["authors"] = [a.strip() for a in re.split(r"[,，、;；]", auth_clean) if a.strip()]
        # Parse right: Venue, Year, Vol(Issue): Pages
        ym = re.search(r"\b((?:19|20)\d{2})\b", right)
        if ym:
            e["year"] = ym.group(1)
            e["venue"] = right[: ym.start()].strip(" ,，.。:")
            tail = right[ym.end() :].strip(" ,，.。")
            vm = re.match(r"(\d+)(?:\(([^)]+)\))?(?:\s*[:：]\s*([\w\-–—]+))?", tail)
            if vm:
                e["volume"] = vm.group(1) or ""
                e["number"] = vm.group(2) or ""
                e["pages"] = (vm.group(3) or "").replace("–", "-").replace("—", "-")
            else:
                pm = re.search(r"[:：]\s*([\w\-–—]+)", tail)
                if pm:
                    e["pages"] = pm.group(1).replace("–", "-").replace("—", "-")
        else:
            e["venue"] = right.rstrip(".。")
        return e

    # APA-style: Authors (Year). Title. Venue, Vol(Issue), Pages.
    apa_m = re.match(r"^(.+?)\s*\((\d{4}[a-z]?)\)\.\s*(.+)$", body_nodoi)
    if apa_m:
        auth_raw, yr_raw, rest = apa_m.group(1).strip(), apa_m.group(2), apa_m.group(3).strip()
        e["year"] = yr_raw[:4]
        auth_clean = re.sub(r",?\s*&\s*", ", ", auth_raw)
        # Keep 'Surname, Initials' pairs intact when splitting APA authors
        if re.search(r"[A-Za-z]+,\s*[A-Z]\.", auth_clean):
            e["authors"] = [a.strip() for a in re.split(r"(?<=\.)\s*,\s*", auth_clean) if a.strip()]
        else:
            e["authors"] = [a.strip() for a in re.split(r"[,，;；]", auth_clean) if a.strip()]
        parts = [p.strip() for p in re.split(r"\.\s+", rest, maxsplit=1)]
        e["title"] = parts[0].rstrip(".")
        if len(parts) > 1:
            vp = parts[1].rstrip(".")
            vm = re.search(r",\s*(\d+)(?:\(([^)]+)\))?(?:,\s*([\w\-–—]+))?$", vp)
            if vm:
                e["venue"] = vp[: vm.start()].strip()
                e["volume"] = vm.group(1) or ""
                e["number"] = vm.group(2) or ""
                e["pages"] = (vm.group(3) or "").replace("–", "-")
            else:
                e["venue"] = vp
        return e

    # Generic fallback: Authors. Title. Venue Year, Vol, Pages
    ym = re.search(r"\b((?:19|20)\d{2})\b", body_nodoi)
    if ym:
        e["year"] = ym.group(1)
    segs = [s.strip() for s in re.split(r"[.。]\s+", body_nodoi) if s.strip()]
    if len(segs) >= 2:
        auth_clean = re.sub(r",?\s*(?:et\s+al\.?|等)\s*$", "", segs[0], flags=re.IGNORECASE)
        e["authors"] = [a.strip() for a in re.split(r"[,，;；]|(?:\s+and\s+)", auth_clean) if a.strip()]
        e["title"] = segs[1].strip('"\'“”')
        if len(segs) >= 3:
            e["venue"] = re.sub(r",?\s*\b(?:19|20)\d{2}\b.*$", "", segs[2]).strip(" ,;:")
    else:
        e["title"] = body_nodoi
    return e if (e["title"] or e["doi"]) else None


def _parse_plaintext_refs(text: str, source_file: str, only_after_ref_heading: bool = False) -> List[Dict[str, Any]]:
    lines = text.splitlines()
    start_idx = 0
    if only_after_ref_heading:
        found = False
        for i, ln in enumerate(lines):
            if re.match(r"^\s*(?:#{1,3}\s*)?(?:References|Bibliography|参考文献)\s*[:：]?\s*$", ln.strip(), re.IGNORECASE):
                start_idx = i + 1
                found = True
        if not found:
            return []

    entries: List[Dict[str, Any]] = []
    for ln in lines[start_idx:]:
        m = re.match(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+\S", ln)
        if not m:
            continue
        num = int(m.group(1) or m.group(2))
        ent = _parse_plaintext_ref_line(ln, num, source_file)
        if ent:
            entries.append(ent)
    return entries


def _parse_json_library(text: str, source_file: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        items = data.get("references") or data.get("entries") or data.get("items") or data.get("bibliography") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []
    out: List[Dict[str, Any]] = []
    for idx, it in enumerate(items or [], start=1):
        if not isinstance(it, dict) or not (it.get("title") or it.get("doi") or it.get("DOI")):
            continue
        # Support CSL-JSON author objects [{family, given}] as well as string lists
        raw_auth = it.get("authors") if "authors" in it else it.get("author")
        authors: List[str] = []
        if isinstance(raw_auth, list):
            for a in raw_auth:
                if isinstance(a, dict):
                    fam = str(a.get("family") or a.get("literal") or "").strip()
                    giv = str(a.get("given") or "").strip()
                    authors.append(f"{fam}, {giv}".strip(", ") if giv else fam)
                elif a:
                    authors.append(str(a).strip())
        elif isinstance(raw_auth, str) and raw_auth.strip():
            authors = [a.strip() for a in re.split(r"\s+and\s+|;|；", raw_auth) if a.strip()]

        year = str(it.get("year") or "")
        if not year and isinstance(it.get("issued"), dict):
            dp = it["issued"].get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                year = str(dp[0][0])

        orig_num = it.get("index") or it.get("num") or it.get("orig_num")
        e = _new_entry(
            key=str(it.get("key") or it.get("id") or f"json_{idx:03d}"),
            source_file=source_file,
            entry_type=str(it.get("entry_type") or it.get("type") or "article"),
            orig_num=int(orig_num) if isinstance(orig_num, int) else idx,
        )
        e["title"] = str(it.get("title") or "")
        e["authors"] = authors
        e["year"] = year
        e["venue"] = str(it.get("venue") or it.get("journal") or it.get("container-title") or "")
        e["volume"] = str(it.get("volume") or "")
        e["number"] = str(it.get("number") or it.get("issue") or "")
        e["pages"] = str(it.get("pages") or it.get("page") or "").replace("--", "-")
        e["doi"] = _norm_doi(str(it.get("doi") or it.get("DOI") or ""))
        e["url"] = str(it.get("url") or it.get("URL") or "")
        out.append(e)
    return out


def _detect_and_parse_file(p: Path) -> Tuple[str, List[Dict[str, Any]]]:
    """Auto-detect file format by extension + content sniffing. Returns (format_name, entries)."""
    text = p.read_text(encoding="utf-8", errors="replace")
    suf = p.suffix.lower()
    if suf == ".bib":
        return "bibtex", _parse_bibtex(text, p.name)
    if suf == ".ris":
        return "ris", _parse_ris(text, p.name)
    if suf == ".enw":
        return "endnote", _parse_endnote_tagged(text, p.name)
    if suf == ".json":
        return "json", _parse_json_library(text, p.name)
    if suf in (".txt", ".md", ".net", ".ciw", ".ref"):
        if re.search(r"^TY\s*-\s*[A-Z]+", text, re.MULTILINE):
            return "ris", _parse_ris(text, p.name)
        if re.search(r"^%0\s+\S", text, re.MULTILINE) and re.search(r"^%T\s+\S", text, re.MULTILINE):
            return "endnote", _parse_endnote_tagged(text, p.name)
        if re.search(r"^RT\s+\S", text, re.MULTILINE) and re.search(r"^T1\s+\S", text, re.MULTILINE):
            return "cnki_refworks", _parse_cnki_refworks(text, p.name)
        if re.search(r"@[A-Za-z]+\s*\{[^,\s]+,", text):
            return "bibtex_in_txt", _parse_bibtex(text, p.name)
        # Standalone reference list vs manuscript with References heading
        is_ref_file = any(k in p.stem.lower() for k in ("ref", "bib", "文献", "cite", "library"))
        refs = _parse_plaintext_refs(text, p.name, only_after_ref_heading=not is_ref_file)
        if refs:
            return ("plaintext_refs" if is_ref_file else "manuscript_embedded_refs"), refs
    return "unparsed", []


# ---------------------------------------------------------------------------
# Deduplication & Integrity Audit
# ---------------------------------------------------------------------------

def _is_preprint(entry: Dict[str, Any]) -> bool:
    blob = " ".join([entry.get("venue", ""), entry.get("url", ""), entry.get("doi", ""), entry.get("key", "")]).lower()
    return any(h in blob for h in PREPRINT_HINTS)


def _completeness_score(entry: Dict[str, Any]) -> int:
    score = sum(1 for k in ("title", "year", "venue", "volume", "number", "pages", "doi") if entry.get(k))
    score += 2 if entry.get("authors") else 0
    if not _is_preprint(entry):
        score += 4  # Strongly prefer peer-reviewed published record over preprint
    if entry.get("doi") and DOI_VALID_RE.match(entry["doi"]):
        score += 1
    return score


def deduplicate_entries(
    raw_entries: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    canonical: List[Dict[str, Any]] = []
    dedup_log: List[Dict[str, Any]] = []
    non_merge: List[Dict[str, Any]] = []
    review_candidates: List[Dict[str, Any]] = []

    for e in raw_entries:
        e_doi = _norm_doi(e.get("doi", ""))
        e_nt = _norm_title(e.get("title", ""))
        e_fa = _first_author_surname(e.get("authors") or [])
        e_surs = _surname_set(e.get("authors") or [])
        matched_idx: Optional[int] = None
        reason = ""

        for idx, c in enumerate(canonical):
            c_doi = _norm_doi(c.get("doi", ""))
            c_nt = _norm_title(c.get("title", ""))
            c_fa = _first_author_surname(c.get("authors") or [])
            c_surs = _surname_set(c.get("authors") or [])

            # 1. Exact DOI match
            if e_doi and c_doi and e_doi == c_doi:
                matched_idx = idx
                reason = f"Exact normalized DOI match ({e_doi})."
                break

            # 2. Exact normalized title + author compatibility
            if e_nt and c_nt and len(e_nt) >= 12 and e_nt == c_nt:
                author_ok = (not e_fa or not c_fa or e_fa == c_fa or bool(e_surs & c_surs))
                if author_ok:
                    matched_idx = idx
                    if _is_preprint(e) != _is_preprint(c):
                        reason = "Preprint-vs-published duplicate (identical normalized title + matching author); retained published version."
                    else:
                        reason = "Exact normalized title + author match across exports."
                    break

            # 3. High-similarity fuzzy title (>= 0.90) + matching first author (handles punctuation/subtitle drift)
            if e_nt and c_nt and min(len(e_nt), len(c_nt)) >= 18:
                ratio = difflib.SequenceMatcher(None, e_nt, c_nt).ratio()
                if ratio >= 0.90 and (e_fa and c_fa and (e_fa == c_fa or len(e_surs & c_surs) >= 1)):
                    matched_idx = idx
                    tag = "Preprint-vs-published" if _is_preprint(e) != _is_preprint(c) else "Cross-database"
                    reason = f"{tag} fuzzy title match (similarity={ratio:.2f}) + matching author '{e_fa}'; retained higher-completeness record."
                    break
                if 0.72 <= ratio < 0.90 and e_fa and c_fa and e_fa == c_fa:
                    review_candidates.append({
                        "entry_a": c["key"], "entry_b": e["key"], "title_similarity": round(ratio, 3),
                        "note": "Possible near-duplicate or revised edition; inspect manually before merging.",
                    })

            # 4. Bilingual / same-year-same-pages candidate hint (never auto-merged blindly)
            if (
                e.get("year") and e.get("year") == c.get("year")
                and e.get("pages") and e.get("pages") == c.get("pages")
                and e_nt != c_nt
            ):
                review_candidates.append({
                    "entry_a": c["key"], "entry_b": e["key"],
                    "note": f"Same year ({e['year']}) and pages ({e['pages']}) with different title scripts/wording — check for bilingual duplicate.",
                })

            # 5. Explicit non-merge protection: same first author + same year + distinct titles
            if e_fa and c_fa and e_fa == c_fa and e.get("year") and e.get("year") == c.get("year") and e_nt != c_nt:
                non_merge.append({
                    "entry_a": c["key"],
                    "entry_b": e["key"],
                    "reason": f"Same first author '{e_fa}' and year {e.get('year')} but distinct titles; kept separate.",
                })

        if matched_idx is not None:
            existing = canonical[matched_idx]
            winner, loser = (e, existing) if _completeness_score(e) > _completeness_score(existing) else (existing, e)
            # Fill missing metadata from loser without overwriting winner's stronger fields
            filled = []
            for k in ("doi", "volume", "number", "pages", "url", "venue", "year", "doc_type_marker"):
                if not winner.get(k) and loser.get(k):
                    winner[k] = loser[k]
                    filled.append(k)
            if not winner.get("authors") and loser.get("authors"):
                winner["authors"] = loser["authors"]
                filled.append("authors")
            aliases = sorted(set((existing.get("merged_keys") or []) + (e.get("merged_keys") or []) + [existing["key"], e["key"]]) - {winner["key"]})
            winner["merged_keys"] = aliases
            orig_nums = sorted(set((existing.get("orig_numbers") or []) + (e.get("orig_numbers") or [])))
            winner["orig_numbers"] = orig_nums
            canonical[matched_idx] = winner
            dedup_log.append({
                "kept_key": winner["key"],
                "merged_key": loser["key"],
                "kept_source": winner.get("source_file", ""),
                "merged_source": loser.get("source_file", ""),
                "fields_backfilled": filled,
                "rationale": reason,
            })
        else:
            e["merged_keys"] = list(e.get("merged_keys") or [])
            canonical.append(e)

    # Assign APA a/b year suffix deterministically by normalized title order
    ay_groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for c in canonical:
        fa = _first_author_surname(c.get("authors") or [])
        yr = c.get("year") or ""
        if fa and yr:
            ay_groups.setdefault((fa, yr), []).append(c)
    for _, grp in ay_groups.items():
        if len(grp) > 1:
            grp.sort(key=lambda x: _norm_title(x.get("title", "")))
            for idx, c in enumerate(grp):
                c["year_disambig"] = chr(ord("a") + idx)
        else:
            grp[0]["year_disambig"] = ""

    return canonical, dedup_log, non_merge, review_candidates


# ---------------------------------------------------------------------------
# Deterministic Formatters (GB/T 7714-2015, APA 7th, IEEE, Nature, BibTeX)
# ---------------------------------------------------------------------------

def _gbt_doc_marker(entry: Dict[str, Any]) -> str:
    if entry.get("doc_type_marker"):
        return f"[{entry['doc_type_marker']}]"
    et = (entry.get("entry_type") or "article").lower()
    if et in ("inproceedings", "conference"):
        return "[C]"
    if et in ("book", "incollection"):
        return "[M]"
    if et in ("phdthesis", "mastersthesis", "thesis"):
        return "[D]"
    if et in ("techreport", "report"):
        return "[R]"
    if et == "standard":
        return "[S]"
    if et == "patent":
        return "[P]"
    if et == "online" or (_is_preprint(entry) and not entry.get("volume")):
        return "[EB/OL]"
    return "[J]"


def format_entry(entry: Dict[str, Any], style: str, index: int) -> str:
    authors = entry.get("authors") or ["[Author Unreported]"]
    title = entry.get("title") or "[Title Unreported]"
    year = (entry.get("year") or "n.d.") + (entry.get("year_disambig") or "" if style == "apa7" else "")
    venue = entry.get("venue") or ""
    vol = entry.get("volume") or ""
    num = entry.get("number") or ""
    pages = entry.get("pages") or ""
    doi = entry.get("doi") or ""
    url = entry.get("url") or ""

    if style == "gbt7714":
        is_cn = _has_cjk(title) or any(_has_cjk(a) for a in authors[:3])
        et_al = ", 等" if is_cn else ", et al"
        auth_str = ", ".join(authors[:3]) + (et_al if len(authors) > 3 else "")
        marker = _gbt_doc_marker(entry)
        vol_part = f", {vol}" + (f"({num})" if num else "") if vol else (f"({num})" if num else "")
        page_part = f": {pages}" if pages else ""
        doi_part = f" DOI: {doi}." if doi else (f" {url}." if (marker == "[EB/OL]" and url) else "")
        venue_part = f" {venue}, {year}{vol_part}{page_part}." if venue else f" {year}."
        return f"[{index}] {auth_str}. {title}{marker}.{venue_part}{doi_part}"

    if style == "apa7":
        # APA 7th: up to 20 authors listed explicitly with '&' before last; >20 uses first 19 + ', ... ' + last
        if len(authors) == 1:
            auth_str = authors[0]
        elif len(authors) <= 20:
            auth_str = ", ".join(authors[:-1]) + ", & " + authors[-1]
        else:
            auth_str = ", ".join(authors[:19]) + ", ... " + authors[-1]
        vol_part = f", {vol}" + (f"({num})" if num else "") if vol else ""
        page_part = f", {pages}" if pages else ""
        doi_part = f" https://doi.org/{doi}" if doi else (f" {url}" if url else "")
        venue_str = f" {venue}{vol_part}{page_part}." if venue else ""
        return f"{auth_str} ({year}). {title}.{venue_str}{doi_part}".strip()

    if style == "ieee":
        auth_str = ", ".join(authors[:6]) + (", et al." if len(authors) > 6 else "")
        vol_part = f", vol. {vol}" if vol else ""
        num_part = f", no. {num}" if num else ""
        page_part = f", pp. {pages}" if pages else ""
        doi_part = f", doi: {doi}." if doi else "."
        venue_part = f", {venue}" if venue else ""
        return f'[{index}] {auth_str}, "{title}"{venue_part}{vol_part}{num_part}{page_part}, {year}{doi_part}'

    if style == "nature":
        auth_str = ", ".join(authors[:5]) + (" et al." if len(authors) > 5 else "")
        vol_part = f" {vol}" if vol else ""
        page_part = f", {pages}" if pages else ""
        doi_part = f" https://doi.org/{doi}" if doi else ""
        return f"{index}. {auth_str} {title}. {venue}{vol_part}{page_part} ({year}).{doi_part}".strip()

    if style == "vancouver":
        auth_str = ", ".join(authors[:6]) + (", et al." if len(authors) > 6 else "")
        vol_part = f"{vol}" + (f"({num})" if num else "") if vol else ""
        vp_part = f";{vol_part}:{pages}" if (vol_part and pages) else (f";{vol_part}" if vol_part else (f":{pages}" if pages else ""))
        venue_part = f" {venue}." if venue else ""
        doi_part = f" doi:{doi}." if doi else ""
        return f"{index}. {auth_str}. {title}.{venue_part} {year}{vp_part}.{doi_part}".strip()

    # BibTeX
    etype = entry.get("entry_type") or "article"
    lines = [f"@{etype}{{{entry['key']},"]
    lines.append(f"  author = {{{' and '.join(authors)}}},")
    lines.append(f"  title = {{{title}}},")
    if venue:
        vkey = "booktitle" if etype in ("inproceedings", "conference") else "journal"
        lines.append(f"  {vkey} = {{{venue}}},")
    if entry.get("year"):
        lines.append(f"  year = {{{entry['year']}}},")
    if vol:
        lines.append(f"  volume = {{{vol}}},")
    if num:
        lines.append(f"  number = {{{num}}},")
    if pages:
        lines.append(f"  pages = {{{pages}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if url:
        lines.append(f"  url = {{{url}}},")
    lines.append("}")
    return "\n".join(lines)


def _format_in_text(
    ordered_nums: List[int],
    order_keys: List[str],
    key_to_entry: Dict[str, Dict[str, Any]],
    style: str,
    superscript: bool = False,
) -> str:
    uniq = sorted(set(ordered_nums))
    if style == "apa7":
        parts = []
        for n in uniq:
            ent = key_to_entry[order_keys[n - 1]]
            auths = ent.get("authors") or ["Unknown"]
            if len(auths) == 1:
                a_disp = _first_author_surname(auths).title() if not _has_cjk(auths[0]) else auths[0]
            elif len(auths) == 2:
                a1 = _author_surname(auths[0]).title() if not _has_cjk(auths[0]) else auths[0]
                a2 = _author_surname(auths[1]).title() if not _has_cjk(auths[1]) else auths[1]
                a_disp = f"{a1} & {a2}"
            else:
                a1 = _author_surname(auths[0]).title() if not _has_cjk(auths[0]) else auths[0]
                a_disp = f"{a1}等" if _has_cjk(auths[0]) else f"{a1} et al."
            yr = (ent.get("year") or "n.d.") + (ent.get("year_disambig") or "")
            parts.append(f"{a_disp}, {yr}")
        return "(" + "; ".join(parts) + ")"

    # Sequential numeric compression [1,2,3] -> [1-3]
    ranges = []
    start = prev = uniq[0]
    for x in uniq[1:]:
        if x == prev + 1:
            prev = x
        else:
            ranges.append(f"{start}-{prev}" if prev >= start + 2 else (f"{start},{prev}" if prev == start + 1 else f"{start}"))
            start = prev = x
    ranges.append(f"{start}-{prev}" if prev >= start + 2 else (f"{start},{prev}" if prev == start + 1 else f"{start}"))
    bracket = "[" + ",".join(ranges) + "]"
    return f"^{bracket}" if superscript else bracket


# ---------------------------------------------------------------------------
# Harbor Contract Helper & Compact Digest
# ---------------------------------------------------------------------------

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


def _detect_requested_style(input_dir: Path) -> Tuple[str, bool]:
    blob_parts: List[str] = []
    for name in ("task.md", "case.json"):
        p = input_dir / name
        if p.is_file():
            blob_parts.append(p.read_text(encoding="utf-8", errors="replace"))
    blob = "\n".join(blob_parts)
    low = blob.lower()
    superscript = bool(re.search(r"superscript|上标|\^\[", low))
    if re.search(r"gb/t\s*7714|gbt7714|国家标准", low):
        return "gbt7714", superscript
    if re.search(r"\bapa\s*7|\bapa7\b|\bapa\b", low):
        return "apa7", False
    if re.search(r"\bvancouver\b|温哥华", low):
        return "vancouver", superscript
    if re.search(r"\bnature\b", low):
        return "nature", superscript
    if re.search(r"\bieee\b", low):
        return "ieee", False
    if re.search(r"\bbibtex\b|\.bib\b", low) and "gbt" not in low:
        return "bibtex", False
    return "gbt7714", superscript


def _scan_manuscript_citations(text: str) -> Dict[str, Any]:
    """Quick diagnostic scan of existing citations in a manuscript (body only, before References)."""
    ref_split = re.split(r"(?m)^\s*(?:#{1,3}\s*)?(?:References|Bibliography|参考文献)\s*[:：]?\s*$", text, maxsplit=1)
    body = ref_split[0]
    pandoc = re.findall(r"\[@[A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*\]", body)
    latex = re.findall(r"\\cite[a-z]*\{[^}]+\}", body)
    numeric = re.findall(r"(?<!\!)\[\s*\d+(?:\s*[,，\-–—]\s*\d+)*\s*\]", body)
    auth_yr = re.findall(r"\([A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-&\s.]+,\s*(?:19|20)\d{2}[a-z]?(?:;\s*[A-Z\u4e00-\u9fff][^)]+,\s*(?:19|20)\d{2}[a-z]?)*\)", body)

    # Check numeric appearance order & gaps
    num_order: List[int] = []
    for tok in numeric:
        inner = tok.strip("[] ")
        for part in re.split(r"[,，]", inner):
            rm = re.match(r"^\s*(\d+)\s*[-–—]\s*(\d+)\s*$", part)
            if rm:
                a, b = int(rm.group(1)), int(rm.group(2))
                if 0 < a <= b <= a + 30:
                    num_order.extend(range(a, b + 1))
            elif part.strip().isdigit():
                num_order.append(int(part.strip()))
    seen_order: List[int] = []
    for x in num_order:
        if x not in seen_order:
            seen_order.append(x)
    out_of_order = seen_order != list(range(1, len(seen_order) + 1)) if seen_order else False

    return {
        "pandoc_cites": len(pandoc),
        "latex_cites": len(latex),
        "numeric_cites": len(numeric),
        "author_year_cites": len(auth_yr),
        "numeric_first_appearance_order": seen_order[:30],
        "numeric_needs_renumbering": out_of_order,
    }


def parse_and_dedup(input_dir: Path, style: str, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_entries: List[Dict[str, Any]] = []
    parsed_files: List[Dict[str, Any]] = []
    manuscript_scans: List[Dict[str, Any]] = []
    contract_keys: List[str] = []

    case_file = input_dir / "case.json"
    if case_file.is_file():
        try:
            contract_keys = sorted(_extract_contract_keys(json.loads(case_file.read_text(encoding="utf-8"))))
        except Exception:
            contract_keys = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in ("case.json", "task.md"):
            continue
        fmt, ents = _detect_and_parse_file(p)
        if ents:
            raw_entries.extend(ents)
            parsed_files.append({"file": str(p.relative_to(input_dir)), "format": fmt, "entries": len(ents)})
        # Also scan markdown/txt/tex files for existing inline citations
        if p.suffix.lower() in (".md", ".txt", ".tex") and not any(k in p.stem.lower() for k in ("ref", "bib", "library")):
            scan = _scan_manuscript_citations(p.read_text(encoding="utf-8", errors="replace"))
            if any(scan[k] > 0 for k in ("pandoc_cites", "latex_cites", "numeric_cites", "author_year_cites")):
                scan["file"] = str(p.relative_to(input_dir))
                manuscript_scans.append(scan)

    canonical, dedup_log, non_merge, review_candidates = deduplicate_entries(raw_entries)

    missing_meta: List[Dict[str, Any]] = []
    suspicious_meta: List[Dict[str, Any]] = []
    for e in canonical:
        miss = [f for f in ("authors", "title", "year", "venue", "doi") if not e.get(f)]
        if miss:
            missing_meta.append({
                "key": e["key"],
                "missing_fields": miss,
                "note": "Do NOT fabricate missing fields; flag for author confirmation.",
            })
        if e.get("doi") and not DOI_VALID_RE.match(e["doi"]):
            suspicious_meta.append({"key": e["key"], "issue": f"Malformed DOI format: '{e['doi']}'"})
        if e.get("year") and e["year"].isdigit():
            yi = int(e["year"])
            if yi < 1800 or yi > 2027:
                suspicious_meta.append({"key": e["key"], "issue": f"Implausible publication year: {yi}"})

    detected_style, detected_superscript = _detect_requested_style(input_dir)
    resolved_style = detected_style if style == "auto" else style

    payload = {
        "raw_count": len(raw_entries),
        "canonical_count": len(canonical),
        "dedup_merges": len(dedup_log),
        "style": resolved_style,
        "detected_style": detected_style,
        "detected_superscript": detected_superscript,
        "parsed_files": parsed_files,
        "manuscript_citation_scans": manuscript_scans,
        "contract_keys_hint": contract_keys,
        "entries": canonical,
        "dedup_log": dedup_log,
        "non_merge_pairs": non_merge,
        "review_candidates": review_candidates,
        "missing_metadata": missing_meta,
        "suspicious_metadata": suspicious_meta,
    }
    (out_dir / "library_canonical.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Emit compact context-saving digest for LLM agents
    digest_lines = [
        "# Reference Library Compact Digest",
        f"- Raw entries: {len(raw_entries)} -> Canonical entries: {len(canonical)} (Merged: {len(dedup_log)})",
        f"- Style: resolved=`{resolved_style}` (detected from task/case: `{detected_style}`, superscript=`{detected_superscript}`)",
        f"- Parsed files: {', '.join(f'{x['file']} ({x['format']}:{x['entries']})' for x in parsed_files) or 'none'}",
    ]
    if contract_keys:
        digest_lines.append(f"- Output contract required fields: {', '.join(contract_keys)}")
    if manuscript_scans:
        digest_lines.append("\n## Manuscript Citation Scan")
        for ms in manuscript_scans:
            digest_lines.append(
                f"- `{ms['file']}`: numeric={ms['numeric_cites']}, pandoc={ms['pandoc_cites']}, "
                f"latex={ms['latex_cites']}, author_year={ms['author_year_cites']}, "
                f"needs_renumbering={ms['numeric_needs_renumbering']}"
            )
    digest_lines.append("\n## Canonical Entries (Use `key` in `[@key]` or preserve `[orig_num]`)")
    for idx, e in enumerate(canonical, start=1):
        fa = (e["authors"][0] if e["authors"] else "NoAuthor")
        yr = e["year"] or "n.d."
        onum = f"orig={e['orig_numbers']}" if e.get("orig_numbers") else ""
        alias = f"aliases={e['merged_keys']}" if e.get("merged_keys") else ""
        miss = [f for f in ("authors", "title", "year", "venue", "doi") if not e.get(f)]
        miss_s = f"MISSING={miss}" if miss else "complete"
        digest_lines.append(
            f"{idx}. `{e['key']}` ({onum} {alias}) | {fa} ({yr}) | {e['title'][:90]} | {e['venue'][:40]} | DOI:{e['doi'] or '-'} | {miss_s}"
        )
    if dedup_log:
        digest_lines.append("\n## Deduplication Decisions")
        for d in dedup_log:
            digest_lines.append(f"- Kept `{d['kept_key']}` <- merged `{d['merged_key']}`: {d['rationale']}")
    if non_merge:
        digest_lines.append("\n## Explicit Non-Merge Pairs")
        for nm in non_merge:
            digest_lines.append(f"- Kept separate `{nm['entry_a']}` vs `{nm['entry_b']}`: {nm['reason']}")
    if review_candidates or suspicious_meta:
        digest_lines.append("\n## Flagged Warnings / Manual Review")
        for rc in review_candidates:
            digest_lines.append(f"- Candidate `{rc['entry_a']}` vs `{rc['entry_b']}`: {rc['note']}")
        for sm in suspicious_meta:
            digest_lines.append(f"- Suspicious `{sm['key']}`: {sm['issue']}")

    (out_dir / "library_digest.md").write_text("\n".join(digest_lines) + "\n", encoding="utf-8")

    return {
        "raw_count": len(raw_entries),
        "canonical_count": len(canonical),
        "dedup_merges": len(dedup_log),
        "non_merge_pairs": len(non_merge),
        "review_candidates": len(review_candidates),
        "missing_metadata_entries": len(missing_meta),
        "suspicious_metadata": len(suspicious_meta),
        "detected_style": detected_style,
        "detected_superscript": detected_superscript,
        "digest_path": str(out_dir / "library_digest.md"),
    }


# ---------------------------------------------------------------------------
# Bidirectional Synchronization & Renumbering
# ---------------------------------------------------------------------------

def _expand_numeric_list(inner: str) -> List[int]:
    out: List[int] = []
    for part in re.split(r"[,，]", inner):
        p = part.strip()
        rm = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", p)
        if rm:
            a, b = int(rm.group(1)), int(rm.group(2))
            if 0 < a <= b <= a + 50:
                out.extend(range(a, b + 1))
        elif p.isdigit():
            out.append(int(p))
    return out


def sync_and_verify(
    library_path: Path,
    manuscript_path: Path,
    style: str,
    out_manuscript: Path,
    out_bib: Path,
    result_path: Optional[Path],
    case_path: Optional[Path],
    report_out: Optional[Path],
    superscript: bool = False,
    sync_numeric: bool = True,
    sync_author_year: bool = True,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    lib = json.loads(library_path.read_text(encoding="utf-8"))
    if style == "auto":
        style = lib.get("detected_style") or lib.get("style") or "gbt7714"
        superscript = superscript or bool(lib.get("detected_superscript", False))
    entries = lib.get("entries") or []
    key_to_entry: Dict[str, Dict[str, Any]] = {}
    orig_num_to_entry: Dict[int, Dict[str, Any]] = {}
    ay_to_entries: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    for e in entries:
        key_to_entry[e["key"]] = e
        for mk in (e.get("merged_keys") or []):
            key_to_entry[mk] = e
        for on in (e.get("orig_numbers") or []):
            orig_num_to_entry[int(on)] = e
        fa = _first_author_surname(e.get("authors") or [])
        yr = (e.get("year") or "").strip()
        if fa and yr:
            ay_to_entries.setdefault((fa, yr), []).append(e)

    full_text = manuscript_path.read_text(encoding="utf-8", errors="replace")
    # Preserve trailing References section replacement cleanly if present in manuscript
    ref_heading_re = re.compile(r"(?m)^(\s*(?:#{1,3}\s*)?(?:References|Bibliography|参考文献)\s*[:：]?\s*)$")
    ref_match = ref_heading_re.search(full_text)
    body_text = full_text[: ref_match.start()] if ref_match else full_text
    ref_heading = ref_match.group(1) if ref_match else None

    order_keys: List[str] = []
    key_to_num: Dict[str, int] = {}
    orphan_keys: Set[str] = set()
    orphan_nums: Set[int] = set()
    ambiguous_ay: List[str] = []
    renumber_map: Dict[str, int] = {}

    def _register(ent: Dict[str, Any]) -> int:
        ck = ent["key"]
        if ck not in key_to_num:
            order_keys.append(ck)
            key_to_num[ck] = len(order_keys)
        return key_to_num[ck]

    # Build combined regex scanning in exact left-to-right appearance order:
    # Group 1: Pandoc [@k1; @k2]
    # Group 2: LaTeX \cite{k1,k2}
    # Group 3: Existing numeric [1], [2, 5], [3-6], ^[1-3] (avoiding markdown images/links [1](url))
    # Group 4: Existing Author-Year (Smith et al., 2020; Chen & Wu, 2021)
    pat_parts = [
        r"\[(@[A-Za-z0-9_:\-.]+(?:\s*;\s*@[A-Za-z0-9_:\-.]+)*)\]",
        r"\\cite[a-z]*\{([^}]+)\}",
    ]
    if sync_numeric:
        pat_parts.append(r"(?<!\!)\^?\[\s*(\d+(?:\s*[,，\-–—]\s*\d+)*)\s*\](?!\()")
    else:
        pat_parts.append(r"(?!)()")
    if sync_author_year:
        pat_parts.append(
            r"\(([A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-&\s.]+?,\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-&\s.]+?,\s*(?:19|20)\d{2}[a-z]?)*)\)"
        )
    else:
        pat_parts.append(r"(?!)()")

    combined_re = re.compile("|".join(pat_parts))

    def _replace(m: re.Match) -> str:
        nums: List[int] = []
        if m.group(1):
            raw_keys = [k.strip().lstrip("@") for k in m.group(1).split(";") if k.strip()]
            for rk in raw_keys:
                ent = key_to_entry.get(rk)
                if ent is None:
                    orphan_keys.add(rk)
                    continue
                nums.append(_register(ent))
        elif m.group(2):
            raw_keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
            for rk in raw_keys:
                ent = key_to_entry.get(rk)
                if ent is None:
                    orphan_keys.add(rk)
                    continue
                nums.append(_register(ent))
        elif m.group(3):
            orig_list = _expand_numeric_list(m.group(3))
            for on in orig_list:
                ent = orig_num_to_entry.get(on)
                if ent is None:
                    orphan_nums.add(on)
                    continue
                new_n = _register(ent)
                renumber_map[str(on)] = new_n
                nums.append(new_n)
        elif m.group(4):
            segs = [s.strip() for s in m.group(4).split(";") if s.strip()]
            matched_any = False
            for seg in segs:
                am = re.match(r"^(.+?),\s*((?:19|20)\d{2})([a-z]?)$", seg)
                if not am:
                    continue
                a_part, yr, disamb = am.group(1).strip(), am.group(2), am.group(3)
                # Extract first surname before 'et al', '&', 'and', '等'
                a_clean = re.split(r"\s+et\s+al\.?|\s*&\s*|\s+and\s+|等", a_part, maxsplit=1)[0].strip()
                fa = _author_surname(a_clean)
                cands = ay_to_entries.get((fa, yr), [])
                if not cands:
                    # Try matching against any entry whose first author starts with fa
                    cands = [e for (kfa, kyr), lst in ay_to_entries.items() if kyr == yr and (kfa == fa or fa in kfa) for e in lst]
                if len(cands) == 1:
                    nums.append(_register(cands[0]))
                    matched_any = True
                elif len(cands) > 1:
                    if disamb:
                        picked = [c for c in cands if c.get("year_disambig") == disamb]
                        if len(picked) == 1:
                            nums.append(_register(picked[0]))
                            matched_any = True
                            continue
                    ambiguous_ay.append(seg)
                else:
                    orphan_keys.add(f"{a_clean},{yr}")
            if not matched_any:
                return m.group(0)

        if not nums:
            return m.group(0)
        return _format_in_text(nums, order_keys, key_to_entry, style, superscript=superscript)

    synced_body = combined_re.sub(_replace, body_text)

    if orphan_keys:
        errors.append(f"Orphan citation key(s) not present in canonical library: {sorted(orphan_keys)}")
    if orphan_nums:
        errors.append(f"Orphan/out-of-range numeric citation(s) not mapped in library: {sorted(orphan_nums)}")
    if ambiguous_ay:
        warnings.append(f"Ambiguous author-year citation(s) (disambiguate with a/b or [@key]): {sorted(set(ambiguous_ay))}")

    bib_lines = [format_entry(key_to_entry[ck], style, i) for i, ck in enumerate(order_keys, start=1)]
    uncited = sorted(e["key"] for e in entries if e["key"] not in key_to_num)
    if uncited:
        warnings.append(f"{len(uncited)} library entry(ies) not cited in manuscript: {uncited[:15]}")

    # Claim-level paragraph-end citation-dump check (>=3 sentences, >=4 refs dumped only at final sentence)
    cite_group_re = re.compile(r"\^?\[(\d+(?:\s*[,，\-–—]\s*\d+)*)\]|\(([^()]+,\s*(?:19|20)\d{2}[a-z]?(?:;\s*[^()]+,\s*(?:19|20)\d{2}[a-z]?)*)\)")
    for p_idx, para in enumerate(re.split(r"\r?\n\s*\r?\n", synced_body.strip()), start=1):
        p_clean = para.strip()
        if not p_clean or p_clean.startswith("#"):
            continue
        sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", p_clean) if s.strip()]
        if len(sents) < 3:
            continue
        earlier_cites = sum(len(cite_group_re.findall(s)) for s in sents[:-1])
        last_matches = cite_group_re.findall(sents[-1])
        last_count = 0
        for m_num, m_ay in last_matches:
            if m_num:
                last_count += len(_expand_numeric_list(m_num))
            elif m_ay:
                last_count += len([x for x in m_ay.split(";") if x.strip()])
        if earlier_cites == 0 and last_count >= 4:
            warnings.append(f"Paragraph {p_idx} places {last_count} citations solely at its final sentence with zero claim-level citations in earlier sentences.")

    # Re-attach synchronized bibliography if manuscript had a References heading
    if ref_heading is not None and bib_lines:
        synced_full = synced_body.rstrip() + "\n\n" + ref_heading.strip() + "\n\n" + "\n".join(bib_lines) + "\n"
    else:
        synced_full = synced_body

    # Structured change_records from unified diff
    diff_lines = list(difflib.unified_diff(
        full_text.splitlines(), synced_full.splitlines(),
        fromfile="a/manuscript", tofile="b/manuscript_synced", n=1, lineterm="",
    ))
    change_records: List[Dict[str, Any]] = []
    for dln in diff_lines:
        m_h = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", dln)
        if m_h:
            change_records.append({
                "action": "citation_sync_and_renumber",
                "orig_line": int(m_h.group(1)),
                "new_line": int(m_h.group(3)),
            })
    if renumber_map:
        change_records.append({"action": "orig_to_new_number_map", "map": renumber_map})

    out_manuscript.parent.mkdir(parents=True, exist_ok=True)
    out_manuscript.write_text(synced_full, encoding="utf-8")
    out_bib.parent.mkdir(parents=True, exist_ok=True)
    out_bib.write_text("\n".join(bib_lines) + ("\n" if bib_lines else ""), encoding="utf-8")

    # Harbor output_contract verification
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
        "style": style,
        "cited_unique_count": len(order_keys),
        "orphan_keys": sorted(orphan_keys),
        "orphan_numbers": sorted(orphan_nums),
        "ambiguous_author_year": sorted(set(ambiguous_ay)),
        "uncited_library_keys": uncited,
        "numbering_map": key_to_num,
        "orig_to_new_number_map": renumber_map,
        "change_records": change_records[:40],
        "checked_contract_keys": sorted(contract_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }
    if report_out:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        report_out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rep


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal reference parser, deduplicator, formatter, and citation sync engine (v3).")
    parser.add_argument("--mode", required=True, choices=["parse-dedup", "sync-and-verify"])
    parser.add_argument("--input-dir", default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--library", default=None)
    parser.add_argument("--manuscript", default=None)
    parser.add_argument("--style", default="auto", choices=["auto", "gbt7714", "apa7", "ieee", "nature", "vancouver", "bibtex"])
    parser.add_argument("--superscript", action="store_true", help="Format numeric in-text citations as ^[1,2]")
    parser.add_argument("--no-sync-numeric", action="store_true", help="Disable auto-remapping of existing [N] markers")
    parser.add_argument("--no-sync-author-year", action="store_true", help="Disable auto-remapping of existing (Author, Year) markers")
    parser.add_argument("--out-manuscript", default=None)
    parser.add_argument("--out-bib", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--report-out", default=None)
    args = parser.parse_args()

    if args.mode == "parse-dedup":
        print(json.dumps(parse_and_dedup(Path(args.input_dir), args.style, Path(args.out_dir)), ensure_ascii=False, indent=2))
        return 0
    rep = sync_and_verify(
        Path(args.library), Path(args.manuscript), args.style,
        Path(args.out_manuscript), Path(args.out_bib),
        Path(args.result) if args.result else None,
        Path(args.case) if args.case else None,
        Path(args.report_out) if args.report_out else None,
        superscript=args.superscript,
        sync_numeric=not args.no_sync_numeric,
        sync_author_year=not args.no_sync_author_year,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
