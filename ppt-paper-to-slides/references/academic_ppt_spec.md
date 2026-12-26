# Academic Presentation Specification (`ppt-paper-to-slides` v4)

## 1. Action Titles & Density Budget
- Every content slide title MUST be a concise **Action Title** stating the quantified takeaway (e.g., *"N-Doped Biochar Cuts Degradation Time by 62% vs. Control"* — NEVER bare `"Results"` or `"Method"`).
- Keep `<= 4` concise bullets per slide/card (`<= 18` words or `<= 40` Chinese characters per bullet).
- Explicitly separate **this paper's contributions** from **cited prior work**; always include a **Limitations & Future Work** slide before Conclusions.
- Never frame schematics (`is_schematic_not_data: true`) as quantitative experimental results.

## 2. Four Publication-Grade Visual Layout Styles (`layout_style` in `slide_plan.json`)
Mix these layouts across slides `2..N` so no deck degenerates into monotonous bullet walls:

1. **`kpi_strip`**: Top row of 2–4 rounded KPI cards with accent bar + takeaways below:
   ```json
   {
     "layout_style": "kpi_strip",
     "claim_title": "Catalyst Achieves 94.2% Removal Efficiency in 30 min",
     "kpis": [
       {"value": "94.2%", "label": "Removal Efficiency", "anchor": "Table 1"},
       {"value": "3.2×", "label": "Rate Constant vs. Ref", "anchor": "Fig. 2b"}
     ],
     "bullets": ["Maintained >90% activity across 5 recycle runs (Fig. 3)."]
   }
   ```
2. **`two_column_cards`**: Symmetric comparison cards with colored accent bars (`left_title`/`left_bullets` vs `right_title`/`right_bullets`). Ideal for *Prior Work vs. Ours*, *Strengths vs. Limitations*, or *Method vs. Validation*.
3. **`figure_evidence`**: Golden-ratio 58% / 40% split placing an aspect-ratio-locked real paper figure (`figure_image` / `figures[]` + original caption) opposite concise analytical bullets.
4. **`academic_table`**: Native editable three-line academic table (`a:tbl`, theme header tint, zebra rows, right-aligned numeric columns, caption) plus optional takeaway bullets below.

## 3. Complementary Speaker Notes
- Minimum 20 chars; Jaccard overlap with slide bullets must stay `<= 0.85`.
- Structure each slide's `speaker_notes` with: `[Transition]`, `[Visual Walkthrough]`, `[Key Caveat / Uncertainty]`, and `[Q&A Backup]`.

## 4. Visual QA Loop
After `build_and_verify_deck.py`, if LibreOffice rendered previews, inspect `/app/work/ppt/deck_contact_sheet.png` (generated strictly in `work/`, never polluting `/app/output/`) to spot crowding, imbalance, or missing figures, and perform 1 targeted layout polish pass if needed.
