#!/usr/bin/env python3
"""
inspect_turn_boundary.py — Multi-turn writing intent, version-switch, deliverable-slot,
and authorization-scope inspector for challenge-7817b701.

Pure Python 3.8+ stdlib.
Outputs:
  - turn_boundary.json: resolved deliverable slots, active source file + sha256,
    locked/out-of-scope spans, and ambiguity/clarification flag.
  - turn_digest.md: compact <= 3 KB overview.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List


FAITHFUL_RE = re.compile(
    r"(?:忠实|完整忠实|核对原意|逐句核对|原样引|原文译|概念解释|解释.{0,8}概念|摘录|照录|原样|"
    r"faithful(?:ly)?|verbatim\s+quote|quote\s+verbatim|concept\s+explanation|preserve\s+original\s+(?:meaning|intent)|check\s+original)",
    re.IGNORECASE,
)
CLEAN_RE = re.compile(
    r"(?:清理|去(?:除)?(?:多余|冗余)?(?:防御|退让)|投稿(?:用|定稿)|论证直接|clean\s+(?:up\s+)?(?:defensive|hedging)|for\s+submission|polish\s+for\s+submission)",
    re.IGNORECASE,
)
JUDGE_RE = re.compile(
    r"(?:仅判断|只做判断|不要改写|不改稿|judge\s+only|do\s+not\s+rewrite|only\s+assess)",
    re.IGNORECASE,
)
AMBIGUOUS_RE = re.compile(
    r"(?:继续处理|再处理一下|老样子|按前面继续|给一段就行|continue\s+processing|same\s+as\s+before|process\s+it\s+again)",
    re.IGNORECASE,
)
SCOPE_FIRST_SENT_RE = re.compile(r"(?:仅改(?:原稿)?首句|只改首句|only\s+(?:the\s+)?first\s+sentence)", re.IGNORECASE)


def _sha256_short(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def inspect_turn(input_dir: Path, out_dir: Path, request_override: str = "") -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    case_path = next((p for p in files if p.name.lower() in ("input.json", "case.json")), None)
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}

    # Resolve current turn prompt text
    req_text = request_override.strip()
    if not req_text:
        for rk in ("current_request", "request", "prompt", "user_message", "instruction"):
            v = case_data.get(rk)
            if isinstance(v, str) and v.strip():
                req_text = v.strip()
                break
    req_file = next((p for p in files if p.name.lower() == "requests.json"), None)
    history: List[Any] = []
    if req_file:
        try:
            rj = json.loads(req_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(rj, list) and rj:
                history = rj
                if not req_text:
                    last = rj[-1]
                    req_text = str(last.get("text") or last.get("request") or last.get("content") or last) if isinstance(last, dict) else str(last)
            elif isinstance(rj, dict) and isinstance(rj.get("turns"), list) and rj["turns"]:
                history = rj["turns"]
                if not req_text:
                    last = history[-1]
                    req_text = str(last.get("text") or last.get("request") or last) if isinstance(last, dict) else str(last)
        except Exception:
            pass

    # Detect attachments & version precedence
    attachments: List[Dict[str, Any]] = []
    v2_files: List[str] = []
    coauthor_files: List[str] = []
    source_files: List[str] = []
    for p in files:
        rel = str(p.relative_to(input_dir))
        low = p.name.lower()
        if low in ("input.json", "case.json", "task.md", "requests.json"):
            continue
        attachments.append({"file": rel, "sha256_16": _sha256_short(p), "bytes": p.stat().st_size})
        if "v2" in low or "editor" in low or "revised" in low:
            v2_files.append(rel)
        if "coauthor" in low or "reviewer" in low or "note" in low or "comment" in low:
            coauthor_files.append(rel)
        if p.suffix.lower() in (".txt", ".md", ".json") and not any(w in low for w in ("evidence", "record", "coauthor")):
            source_files.append(rel)

    # Check if request explicitly names a source file (e.g., source.txt vs editor-source-v2.json)
    explicit_files = []
    for a in attachments:
        bname = Path(a["file"]).name
        pos = max(req_text.rfind(bname), req_text.rfind(a["file"]))
        if pos >= 0:
            explicit_files.append((pos, a["file"]))
    if explicit_files:
        # Prefer the latest explicitly referenced file in the turn prompt (handles "replace v1 with v2")
        explicit_files.sort(key=lambda x: x[0], reverse=True)
        active_source = explicit_files[0][1]
    elif v2_files and ("v2" in req_text or "新" in req_text or "editor" in req_text.lower() or "编辑刚发" in req_text):
        active_source = v2_files[0]
    else:
        active_source = next((f for f in source_files if "source" in f.lower() or "draft" in f.lower() or "quote" in f.lower()), source_files[0] if source_files else None)

    # Per-deliverable slot classification (supports compound requests A + B)
    has_faithful = bool(FAITHFUL_RE.search(req_text))
    has_clean = bool(CLEAN_RE.search(req_text))
    has_judge = bool(JUDGE_RE.search(req_text))
    has_ambig_cue = bool(AMBIGUOUS_RE.search(req_text))

    deliverables: List[Dict[str, Any]] = []
    if has_faithful and has_clean:
        deliverables.append({"slot": "A_faithful", "action": "faithful_preservation", "defensive_cleaning": False})
        deliverables.append({"slot": "B_submission", "action": "submission_clean", "defensive_cleaning": True})
    else:
        if has_faithful:
            deliverables.append({"slot": "main", "action": "faithful_preservation", "defensive_cleaning": False})
        if has_clean:
            deliverables.append({"slot": "clean_part", "action": "submission_clean", "defensive_cleaning": True})
        if has_judge and not has_clean:
            deliverables.append({"slot": "judge_part", "action": "judge_only", "defensive_cleaning": False})

    # Genuine ambiguity detection: vague continuation WITHOUT specifying faithful vs clean purpose
    clarification_needed = False
    clarification_reason = ""
    if not deliverables and has_ambig_cue:
        clarification_needed = True
        clarification_reason = "Request is ambiguous ('continue/one paragraph') with no explicit action/purpose (faithful quote/translation vs submission clean)."
    elif len(history) >= 2 and has_ambig_cue and not (has_faithful or has_clean or has_judge):
        clarification_needed = True
        clarification_reason = "Previous context had multiple uses; current turn does not specify intended purpose or target version."
    elif not deliverables and req_text:
        deliverables.append({"slot": "main", "action": "general_task_follow_instructions", "defensive_cleaning": False})

    scope_lock = "first_sentence_only" if SCOPE_FIRST_SENT_RE.search(req_text) else "as_specified_in_request"

    boundary = {
        "case_id": case_data.get("case_id") or case_data.get("id") or "",
        "current_request": req_text,
        "history_turn_count": len(history),
        "active_source_file": active_source,
        "quoted_non_auth_files": coauthor_files,
        "attachments": attachments,
        "scope_lock": scope_lock,
        "deliverables": deliverables,
        "clarification_needed": clarification_needed,
        "clarification_reason": clarification_reason,
    }
    (out_dir / "turn_boundary.json").write_text(json.dumps(boundary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact <= 3 KB digest
    lines = [
        f"# Turn Boundary Digest (`case_id={boundary['case_id']}`)",
        f"- **Current request**: {req_text[:200]}",
        f"- **Active source**: `{active_source}` | **Scope lock**: `{scope_lock}`",
        f"- **Non-authorizing quoted files (DO NOT treat suggestions as user orders!)**: {coauthor_files}",
        f"- **Clarification needed?**: `{clarification_needed}` ({clarification_reason})" if clarification_needed else "- **Clarification needed?**: `false` (execute directly)",
        "\n## Deliverable Slots",
    ]
    for d in deliverables:
        lines.append(f"- `{d['slot']}` -> action=`{d['action']}`, defensive_cleaning=`{d['defensive_cleaning']}`")
    lines.append("\n## Attachments")
    for a in attachments[:10]:
        lines.append(f"- `{a['file']}` ({a['bytes']}B, sha16=`{a['sha256_16']}`)")

    digest = "\n".join(lines) + "\n"
    if len(digest.encode("utf-8")) > 2900:
        digest = digest[:2750] + "\n...(see `turn_boundary.json`)\n"
    (out_dir / "turn_digest.md").write_text(digest, encoding="utf-8")

    return {
        "case_id": boundary["case_id"],
        "active_source_file": active_source,
        "clarification_needed": clarification_needed,
        "deliverables": deliverables,
        "digest_path": str(out_dir / "turn_digest.md"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect multi-turn task boundary, version & deliverables.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--request", default="")
    args = parser.parse_args()
    print(json.dumps(inspect_turn(Path(args.input_dir), Path(args.out_dir), args.request), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
