#!/usr/bin/env python3
"""
build_edit_plan.py (v2) — Exact character/symbol/unit locks, CJK-aware balanced
line wrapping, bilingual layout ordering, and high-precision image-edit prompts
for plotting-g04-bilingual-text-fix (challenge-f2630d48 / G04).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List


CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
SCI_SYMBOLS_RE = re.compile(
    r"[α-ωΑ-ΩμµΔλσρτφψω°℃℉Å±×÷≤≥≈≠→←↔·′″∞∝⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉%‰]"
)
UNIT_PAT = (
    r"(?:μM|µM|mM|nM|pM|mg/kg|mg/mL|μg/mL|µg/mL|cm[-⁻¹123]*|cm[²³]|m[²³]|kg/m[³3]|g/cm[³3]"
    r"|mA/cm[²2]|A/g|mAh/g|kJ/mol|kcal/mol|wt%|vol%|at%|mol%|V\s+vs\.?\s+RHE"
    r"|MPa|kPa|GPa|nm|μm|µm|mm|cm|mL|μL|µL|kg|ms|min|hr|h|s|Hz|rpm|kV|mV|eV|°C|℃|℉|K|Å|%)"
)
NUM_UNIT_RE = re.compile(rf"\d+(?:\.\d+)?(?:\s*{UNIT_PAT})?", re.I)


def _visual_width(text: str) -> float:
    return sum(1.0 if CJK_RE.match(ch) else 0.55 for ch in text)


def _smart_wrap(text: str, max_chars: int = 24) -> List[str]:
    """CJK-aware balanced wrap protecting number+unit pairs from splitting."""
    s = " ".join(str(text or "").split())
    if not s:
        return []
    # Treat max_chars as visual width budget in Latin-ish/CJK balanced units
    max_w = max(8.0, float(max_chars) * 0.68 if CJK_RE.search(s) else float(max_chars) * 0.58)
    if _visual_width(s) <= max_w:
        return [s]

    has_cjk_no_space = bool(CJK_RE.search(s)) and s.count(" ") < max(1, len(s) // 10)
    if has_cjk_no_space:
        # Break cleanly at punctuation boundaries or balanced midpoint without splitting ASCII/numbers
        puncts = [m.end() for m in re.finditer(r"[、；，。—–/|]|(?=\()", s) if 2 <= m.end() <= len(s) - 2]
        lines: List[str] = []
        cur_start = 0
        while _visual_width(s[cur_start:]) > max_w and len(lines) < 3:
            target_mid = cur_start + len(s[cur_start:]) // 2
            cands = [p for p in puncts if cur_start + 2 <= p <= len(s) - 2 and _visual_width(s[cur_start:p]) <= max_w * 1.15]
            if cands:
                split_at = min(cands, key=lambda p: abs(p - target_mid))
            else:
                # Avoid splitting inside an ASCII number/unit run
                split_at = target_mid
                for off in range(0, len(s[cur_start:]) // 2):
                    for cand in (target_mid + off, target_mid - off):
                        if cur_start + 2 <= cand <= len(s) - 2:
                            if not (s[cand - 1].isascii() and s[cand - 1].isalnum() and s[cand].isascii() and s[cand].isalnum()):
                                split_at = cand
                                break
                    else:
                        continue
                    break
            seg = s[cur_start:split_at].strip()
            if seg:
                lines.append(seg)
            cur_start = split_at
        tail = s[cur_start:].strip()
        if tail:
            lines.append(tail)
        return lines

    # Protect number+unit pairs with non-breaking space
    protected = re.sub(rf"(\d+(?:\.\d+)?)\s+({UNIT_PAT})", "\\1\u00a0\\2", s, flags=re.I)
    words = protected.split(" ")
    lines_en: List[str] = []
    cur = ""
    for w in words:
        wr = w.replace("\u00a0", " ")
        cand = f"{cur} {wr}".strip() if cur else wr
        if cur and len(cand) > max_chars:
            lines_en.append(cur)
            cur = wr
        else:
            cur = cand
    if cur:
        lines_en.append(cur)

    # Balance 2-line wraps if second line is disproportionately short
    if len(lines_en) == 2 and len(lines_en[1]) < max(5, len(lines_en[0]) * 0.35):
        mid = len(protected) // 2
        best_split = min((m.start() for m in re.finditer(r"\s+", protected)), key=lambda pos: abs(pos - mid), default=None)
        if best_split is not None:
            left = protected[:best_split].replace("\u00a0", " ").strip()
            right = protected[best_split:].replace("\u00a0", " ").strip()
            if left and right:
                return [left, right]
    return lines_en


def _extract_protected_tokens(text: str) -> Dict[str, List[str]]:
    symbols = list(dict.fromkeys(SCI_SYMBOLS_RE.findall(text)))
    num_units = [x.strip() for x in dict.fromkeys(NUM_UNIT_RE.findall(text)) if x.strip()]
    return {"symbols": symbols, "numbers_and_units": num_units}


def _resolve_target_fields(item: Dict[str, Any], lang_mode: str, bi_order: str) -> Dict[str, str]:
    src = str(item.get("source_text") or item.get("wrong_text") or item.get("original") or "").strip()
    en = str(item.get("en") or item.get("english") or "").strip()
    zh = str(item.get("zh") or item.get("chinese") or "").strip()
    target = str(item.get("target_text") or item.get("correct_text") or item.get("corrected") or "").strip()

    if lang_mode == "bilingual":
        if not target and (en or zh):
            if en and zh:
                if bi_order == "zh_above_en":
                    target = f"{zh}\n{en}"
                elif bi_order == "inline":
                    target = f"{en} ({zh})"
                else:
                    target = f"{en}\n{zh}"
            else:
                target = en or zh
    elif lang_mode == "en" and en and not target:
        target = en
    elif lang_mode == "zh" and zh and not target:
        target = zh
    return {"source_text": src, "en": en, "zh": zh, "target_text": target}


def build_plan(brief: Dict[str, Any], wrap_chars: int = 24) -> Dict[str, Any]:
    lang_mode = str(brief.get("language_mode") or "unspecified")
    bi_order = str(brief.get("bilingual_order") or "en_above_zh")
    font_req = brief.get("font_requirements") or {}
    edits = brief.get("label_edits") or []

    planned_edits: List[Dict[str, Any]] = []
    for idx, item in enumerate(edits, 1):
        eid = str(item.get("id") or f"L{idx:02d}")
        fields = _resolve_target_fields(item, lang_mode, bi_order)
        loc = str(item.get("location") or item.get("region") or item.get("target_object") or "as annotated in figure")
        issue = str(item.get("issue") or item.get("error_type") or item.get("notes") or "correct/update label")

        wrap_lines: List[str] = []
        if lang_mode == "bilingual" and fields["en"] and fields["zh"]:
            en_l = _smart_wrap(fields["en"], wrap_chars)
            zh_l = _smart_wrap(fields["zh"], wrap_chars)
            if bi_order == "zh_above_en":
                wrap_lines = zh_l + en_l
            elif bi_order == "inline":
                wrap_lines = [f"{fields['en']} ({fields['zh']})"]
            else:
                wrap_lines = en_l + zh_l
        elif fields["target_text"]:
            for seg in fields["target_text"].splitlines():
                wrap_lines.extend(_smart_wrap(seg, wrap_chars))

        combined = " ".join(wrap_lines) if wrap_lines else fields["target_text"]
        planned_edits.append({
            "id": eid,
            "location": loc,
            "issue_type": issue,
            "source_text": fields["source_text"],
            "target_text": fields["target_text"],
            "en": fields["en"],
            "zh": fields["zh"],
            "suggested_lines": wrap_lines,
            "protected_tokens": _extract_protected_tokens(combined),
        })

    return {
        "case_id": brief.get("case_id") or "",
        "language_mode": lang_mode,
        "bilingual_order": bi_order,
        "font_requirements": font_req,
        "source_images": [img.get("rel_path") for img in (brief.get("source_images") or [])],
        "planned_edits": planned_edits,
        "resources": brief.get("resources") or {},
    }


def render_prompt(plan: Dict[str, Any]) -> str:
    lang = plan["language_mode"]
    lang_rule = {
        "en": "STRICT ENGLISH ONLY — render ONLY English labels. NEVER translate into Chinese and DO NOT generate extra Chinese or bilingual versions.",
        "zh": "STRICT CHINESE ONLY — render ONLY the provided Chinese terms plus exact scientific symbols/units. DO NOT generate extra unrequested English-only versions.",
        "bilingual": f"STRICT ENGLISH + CHINESE BILINGUAL (order={plan.get('bilingual_order', 'en_above_zh')}) — render BOTH exact English and exact Chinese strings cleanly paired; keep BOTH languages 100% complete with clear font-size hierarchy.",
    }.get(lang, "STRICTLY follow the exact target language version specified in task.md / case.json.")

    font_req = plan.get("font_requirements") or {}
    font_str = json.dumps(font_req, ensure_ascii=False) if font_req else "Match original clean sans-serif scientific typography; keep uniform hierarchy across labels."

    lines = [
        "Surgically edit ONLY the target text labels in the provided scientific figure while leaving ALL non-target artwork, curves, arrows, shapes, colors, panels, and unedited labels 100% unchanged.",
        "",
        f"[LANGUAGE_VERSION_LOCK]\n{lang_rule}",
        "",
        "[EXACT_CHARACTER_AND_SYMBOL_TABLE]",
    ]
    if not plan["planned_edits"]:
        lines.append("- Read exact target labels verbatim from case.json / task.md; verify every character, unit, and symbol.")
    else:
        for e in plan["planned_edits"]:
            wrapped = " / ".join(e["suggested_lines"]) if e["suggested_lines"] else e["target_text"]
            locks = e["protected_tokens"]
            lines.append(
                f"- {e['id']} ({e['location']}): replace {e['source_text']!r} -> EXACTLY {e['target_text']!r}"
                + (f" | wrapped_lines: [{wrapped}]" if len(e["suggested_lines"]) > 1 else "")
                + (f" | locked_symbols: {locks['symbols']}" if locks["symbols"] else "")
                + (f" | locked_nums_units: {locks['numbers_and_units']}" if locks["numbers_and_units"] else "")
            )

    lines += [
        "",
        f"[TYPOGRAPHY_AND_COLLISION_GUARD]\nFont specification: {font_str}",
        "- Zero truncation: NEVER delete scientific qualifiers, Greek letters (α/β/γ/Δ/λ/μ), subscripts/superscripts, degree/temperature signs, or units.",
        "- Seamless background color match behind every replaced label (no visible patch box or smudge).",
        "- Avoid collisions with arrows, curves, borders, or adjacent labels; if tight, wrap symmetrically, scale slightly within hierarchy, or place cleanly in adjacent margin with a thin crisp leader line.",
        "",
        "[NON_TARGET_INVARIANCE]",
        "- KEEP ALL NON-TARGET CURVES, ARROWS, SHAPES, COLORS, AND BACKGROUND PIXELS 100% IDENTICAL.",
        "- Do NOT redraw, recolor, resize, shift, or delete any non-target icon, curve, arrow, axis tick, border, or unedited text label.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build G04 typography edit plan and locked image-edit prompt (v2).")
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
    print(f"Built G04 v2 edit_plan ({len(plan['planned_edits'])} labels, lang={plan['language_mode']}) -> {args.plan_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
