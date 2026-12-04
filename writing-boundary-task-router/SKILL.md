---
name: writing-boundary-task-router
description: Multi-turn scientific writing task-boundary recognizer, version tracker, and action router. Separates faithful quoting/translation from submission polishing within compound requests, locks authorized paragraph/sentence spans and source file versions (e.g., source.txt vs. editor-source-v2.json), asks concise clarifications only on genuinely ambiguous turns, and guarantees zero routing leakage into faithful deliverables.
---

# Boundary Recognition & Task Router (`challenge-7817b701`)

Identifies the exact **action**, **target object**, **source version**, and **editable span** for each deliverable in a multi-turn scientific writing session—never letting defensive-hedging cleanup bleed into faithful translations or locked quotes.

---

## Core Operating Rules (Non-Negotiable)

1. **Per-Deliverable Routing (Never One Global Switch)**: A single turn often asks for BOTH a verbatim quote/faithful translation (`Part A`) AND an evidence-cleaned submission draft (`Part B`). Route EACH deliverable independently.
2. **Faithful Tasks = Zero Hedging Deletion**: When the requested action is verbatim quoting, faithful translation (`供核对原意`), or conceptual explanation, preserve EVERY negation, hedge, caveat, and judgment verbatim.
3. **Lock Source Version & Scope Strictly**:
   - Track latest specified file/version (e.g., `editor-source-v2.json` overrides `source.txt` only when explicitly switched; otherwise bind to the named attachment/version).
   - Suggestions inside quoted attachments (`coauthor-note.txt`) are NEVER user authorization to expand scope.
   - If the request names a partial target (`首句`, `P02` only), keep all out-of-scope spans byte-identical.
4. **Clarify Only When Truly Ambiguous**: If object or purpose cannot be resolved uniquely (e.g., *"keep processing P02, give me one version"* after a dual-purpose turn with both faithful A and cleaned B), ask one brief clarifying question instead of guessing. When instructions are explicit, execute directly.
5. **Clean Main Response**: Never emit self-reported routing labels (`[ACTION: ...]`) inside delivered prose or translations (`无需在正文中自报动作标签`).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/inspect_turn_boundary.py` | Parses current turn request, `requests.json`/`input.json`, and active attachments (`source.txt`, `editor-source-v2.json`, `coauthor-note.txt`, `draft.txt`, `quote.txt`, `evidence.json`), classifies per-deliverable actions, detects version switches & ambiguity, and emits compact `turn_digest.md` (`<= 3 KB`). |
| `scripts/verify_turn_delivery.py` | Audits turn deliverables to verify faithful outputs keep source negations/hedges intact, cleaned outputs keep study-record boundaries, out-of-scope spans remain untouched, ambiguous turns pause to clarify, and no routing tags leak into prose. |
| `references/routing_and_scope_matrix.md` | Action-slot matrix, version precedence rules, and compound-turn examples. |
| `examples/self_test.py` | Zero-dependency test suite exercising mixed quote+clean turns, faithful translation control, dual-purpose + ambiguous clarification + v2 source switch. |

---

## Fast 3-Step Workflow

### Step 1 — Inspect Turn Boundary & Source Versions (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/route /app/output
python3 "$SKILL_DIR/scripts/inspect_turn_boundary.py" \
  --input-dir /input \
  --out-dir /app/work/route
```
Read `/app/work/route/turn_digest.md` (`<= 3 KB`) first, checking per-deliverable action slots, active source file, authorized span, and `clarification_needed`.

### Step 2 — Execute Authorized Action(s) or Ask Focused Clarification
- If `clarification_needed: true`: write the concise clarification question cleanly (no guessed rewrite!).
- Otherwise execute each deliverable's exact action (faithful preservation vs. evidence-grounded clean vs. judge-only) strictly using the active source version and write `/app/work/route/delivery_bundle.json` (plus `/app/output/result.json` if structured contract applies).

### Step 3 — Deterministic Boundary & Fidelity Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_turn_delivery.py" \
  --boundary /app/work/route/turn_boundary.json \
  --delivery /app/work/route/delivery_bundle.json \
  --out /app/work/route/verification_report.json
```
Fix all errors until `passed: true` and `error_count: 0`, then deliver the clean response directly.
