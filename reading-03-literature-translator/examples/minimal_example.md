# Minimal Invocation Example (Illustrative Only)

> **[ILLUSTRATIVE EXAMPLE — NOT A FORMAL BENCHMARK RESULT]**
> Synthetic minimal input and illustrative output demonstrating workflow commands and verification.

## Commands
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/segment_and_glossary.py" --input-dir /input --out-dir /app/work/trans
# Lock glossary -> /app/work/trans/glossary_locked.json
# Translate aligned segments -> /app/work/trans/bilingual_aligned.json & /app/output/result.json
python3 "$SKILL_DIR/scripts/verify_translation_fidelity.py" \
  --segments /app/work/trans/segments.json \
  --translation /app/work/trans/bilingual_aligned.json \
  --glossary /app/work/trans/glossary_locked.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/trans/fidelity_report.json
```

## Illustrative Bilingual Segment (`[EXAMPLE]`)
```json
{
  "para_id": "P0001",
  "section": "Results",
  "location": {"file": "paper.json", "paragraph_id": "P0001"},
  "source_text": "Photothermal conversion efficiency (PCE) reached 42.5% [3], although dark toxicity did not significantly increase.",
  "translated_text": "光热转换效率（PCE）达到 42.5% [3]，尽管暗毒性并未显著增加。",
  "translation_notes": "Locked PCE -> 光热转换效率（PCE）; preserved exact value 42.5%, citation [3], and negation 'did not significantly increase'.",
  "needs_human_review": false
}
```
