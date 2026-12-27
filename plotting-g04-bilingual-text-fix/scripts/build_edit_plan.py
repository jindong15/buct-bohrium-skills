#!/usr/bin/env python3
"""
build_edit_plan.py — Generates exact character/symbol locks, smart scientific line-wrapping
suggestions, and constraint-locked image-edit prompts for plotting-g04-bilingual-text-fix.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
SCI_SYMBOLS_RE = re.compile(r"[α-ωΑ-ΩμµΔλσρτφψω°℃℉Å±×÷≤≥≈≠→←↔⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉%‰]")
UNIT_PAT = r"(?:μM|µM|mM|nM|pM|mg/kg|mg/mL|μg/mL|µg/mL|cm[-⁻¹123]*|kg/m[³3]|g/cm[³3]|mA/cm[²2]|MPa|kPa|GPa|nm|μm|µm|mm|cm|kg|ms|min|hr|h|s|Hz|kV|mV|eV|°C|℃|℉|Å|K|%)"
NUM_UNIT_RE = re.compile(rf"\d+(?:\.\d+)?(?:\s*{UNIT_PAT})?", re.I)


def _smart_wrap(text: str, max_chars: int = 24) -> List[str]:
    """Wrap long English/scientific labels cleanly without detaching numbers from units."""
    s = " ".join(str(text or "").split())
    if not s or len(s) <= max_chars:
        return [s] if s else []
    # CJK-aware balanced wrapping for space-free Chinese strings
    if CJK_RE.search(s) and s.count(" ") < max(1, len(s) // 10):
        vis = sum(1.0 if CJK_RE.match(ch) else 0.55 for ch in s)
        if vis <= max(8.0, max_chars * 0.72):
            return [s]
        mid = len(s) // 2
        puncts = [m.end() for m in re.finditer(r"[、；，。—–/|]|(?=\()", s) if 2 <= m.end() <= len(s) - 2]
        split_at = min(puncts, key=lambda p: abs(p - mid)) if puncts else mid
        while split_at < len(s) - 1 and s[split_at - 1].isascii() and s[split_at - 1].isalnum() and s[split_at].isascii() and s[split_at].isalnum():
            split_at += 1
        left, right = s[:split_at].strip(), s[split_at:].strip()
        return [left, right] if (left and right) else [s]
    # Protect number+unit pairs with non-breaking placeholder during splitting
    protected = re.sub(r"(\d+(?:\.\d+)?)\s+([A-Za-zμ°%/⁻¹²³]+)", "\\1\u00a0\\2", s)
    words = protected.split(" ")
    lines: List[str] = []
    cur = ""
    for w in words:
        w_restored = w.replace("\u00a0", " ")
        cand = f"{cur} {w_restored}".strip() if cur else w_restored
        if cur and len(cand) > max_chars:
            lines.append(cur)
            cur = w_restored
        else:
            cur = cand
    if cur:
        lines.append(cur)
    # Balance 2-line wraps if the second line is tiny (< 35% of first)
    if len(lines) == 2 and len(lines[1]) < max(5, len(lines[0]) * 0.35):
        mid = len(s) // 2
        best_split = None
        best_dist = 999
        for m in re.finditer(r"\s+", protected):
            d = abs(m.start() - mid)
            if d < best_dist:
                best_dist = d
                best_split = m.start()
        if best_split is not None:
            left = protected[:best_split].replace("\u00a0", " ").strip()
            right = protected[best_split:].replace("\u00a0", " ").strip()
            if left and right:
                return [left, right]
    return lines


def _extract_protected_tokens(text: str) -> Dict[str, List[str]]:
    symbols = list(dict.fromkeys(SCI_SYMBOLS_RE.findall(text)))
    num_units = list(dict.fromkeys(NUM_UNIT_RE.findall(text)))
    return {
        "symbols": symbols,
        "numbers_and_units": [x for x in num_units if x.strip()],
    }


def _resolve_target_fields(item: Dict[str, Any], lang_mode: str) -> Dict[str, str]:
    src = str(item.get("source_text") or item.get("wrong_text") or item.get("original") or "").strip()
    en = str(item.get("en") or item.get("english") or "").strip()
    zh = str(item.get("zh") or item.get("chinese") or "").strip()
    target = str(item.get("target_text") or item.get("correct_text") or item.get("corrected") or "").strip()

    if lang_mode == "bilingual":
        if not target and (en or zh):
            if en and zh:
                target = f"{en}\n{zh}"
            else:
                target = en or zh
    elif lang_mode == "en":
        if en and not target:
            target = en
    elif lang_mode == "zh":
        if zh and not target:
            target = zh

    return {"source_text": src, "en": en, "zh": zh, "target_text": target}


def build_plan(brief: Dict[str, Any], wrap_chars: int = 24) -> Dict[str, Any]:
    lang_mode = str(brief.get("language_mode") or "unspecified")
    font_req = brief.get("font_requirements") or {}
    edits = brief.get("label_edits") or []

    planned_edits: List[Dict[str, Any]] = []
    for idx, item in enumerate(edits, 1):
        eid = str(item.get("id") or f"L{idx:02d}")
        fields = _resolve_target_fields(item, lang_mode)
        loc = str(item.get("location") or item.get("region") or item.get("target_object") or "as annotated in figure")
        issue = str(item.get("issue") or item.get("error_type") or item.get("notes") or "correct/update label")

        wrap_lines: List[str] = []
        if lang_mode == "bilingual" and fields["en"] and fields["zh"]:
            wrap_lines = _smart_wrap(fields["en"], wrap_chars) + [fields["zh"]]
        elif fields["target_text"]:
            for seg in fields["target_text"].splitlines():
                wrap_lines.extend(_smart_wrap(seg, wrap_chars))

        combined_target = " ".join(wrap_lines) if wrap_lines else fields["target_text"]
        locks = _extract_protected_tokens(combined_target)
        planned_edits.append(
            {
                "id": eid,
                "location": loc,
                "issue_type": issue,
                "source_text": fields["source_text"],
                "target_text": fields["target_text"],
                "en": fields["en"],
                "zh": fields["zh"],
                "suggested_lines": wrap_lines,
                "protected_tokens": locks,
            }
        )

    return {
        "case_id": brief.get("case_id") or "",
        "language_mode": lang_mode,
        "font_requirements": font_req,
        "source_images": [img.get("rel_path") for img in (brief.get("source_images") or [])],
        "planned_edits": planned_edits,
        "resources": brief.get("resources") or {},
    }


def render_prompt(plan: Dict[str, Any]) -> str:
    lang = plan["language_mode"]
    lang_rule = {
        "en": "STRICT ENGLISH ONLY — render ONLY English labels; NEVER translate any label into Chinese.",
        "zh": "STRICT CHINESE ONLY — render ONLY the provided Chinese terms plus required scientific symbols/units.",
        "bilingual": "STRICT ENGLISH + CHINESE BILINGUAL — render primary English line(s) paired cleanly with the Chinese line underneath or beside per hierarchy; keep BOTH languages complete.",
    }.get(lang, "STRICTLY follow the exact target language version specified in task.md / case.json.")

    font_req = plan.get("font_requirements") or {}
    font_str = json.dumps(font_req, ensure_ascii=False) if font_req else "Match original clean sans-serif scientific typography; use slightly smaller secondary font for Chinese subtitle if bilingual."

    lines = [
        "Edit ONLY the specified text labels in the provided scientific figure while keeping ALL artwork, curves, arrows, shapes, colors, panels, and non-target text 100% unchanged.",
        f"Source image(s): {plan.get('source_images', [])} — preserve exact original aspect ratio and pixel dimensions.",
        "",
        f"[LANGUAGE_VERSION_LOCK]\n{lang_rule}",
        "",
        f"[TYPOGRAPHY_AND_LAYOUT]\nFont specification: {font_str}",
        "- Never drop scientific qualifiers, units, Greek letters, subscripts, superscripts, or digits.",
        "- Use balanced multi-line wrapping or modest uniform font scaling + slight box shift along clean background so no text overlaps adjacent icons, arrows, or lines.",
        "- Seamless background match behind every replaced label (no blurry smudge box or mismatched background tint).",
        "",
        "[EXACT_LABEL_REPLACEMENTS]",
    ]
    if not plan["planned_edits"]:
        lines.append("- Read exact target labels directly from case.json / task.md and verify every character verbatim.")
    else:
        for e in plan["planned_edits"]:
            wrapped = " / ".join(e["suggested_lines"]) if e["suggested_lines"] else e["target_text"]
            lines.append(
                f"- {e['id']} ({e['location']}): replace {e['source_text']!r} -> EXACTLY {e['target_text']!r}"
                + (f" | recommended line breaks: [{wrapped}]" if len(e["suggested_lines"]) > 1 else "")
                + (f" | locked symbols/units: {e['protected_tokens']}" if e["protected_tokens"]["symbols"] or e["protected_tokens"]["numbers_and_units"] else "")
            )
    lines.extend(
        [
            "",
            "[NON_TARGET_INVARIANCE]",
            "- Preserve all unmentioned shapes, colors, icons, connecting arrows, panel borders, and unedited labels identical to the source image.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build G04 typography edit plan and locked image-edit prompt.")
    parser.add_argument("--brief", default="/app/work/case_brief.json")
    parser.add_argument("--plan-out", default="/app/work/edit_plan.json")
    parser.add_argument("--prompt-out", default="/app/work/edit_prompt.txt")
    parser.add_argument("--wrap-chars", type=int, default=24)
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8", errors="replace"))
    plan = build_plan(brief, wrap_chars=args.wrap_chars)
    prompt = render_prompt(plan)

    Path(args.plan_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.plan_out).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(args.prompt_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.prompt_out).write_text(prompt, encoding="utf-8")
    print(f"Built edit_plan ({len(plan['planned_edits'])} labels, lang={plan['language_mode']}) -> {args.plan_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
