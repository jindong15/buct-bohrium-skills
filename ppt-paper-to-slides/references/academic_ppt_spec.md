# Academic PPT Structure, `slide_plan.json` Schema & Verification Spec (`ppt-c7b80f0d` v3)

## 1. Claim-First Narrative Arc (Calibrated to Audience & Time)
1. **Title & Context (`role="cover"`)**: Paper title, authors, affiliation, date, and concise framing subtitle.
2. **Problem & Research Gap (`role="background"`)**: Why the problem matters and what prior work leaves unsolved (clearly attribute prior work vs. this paper).
3. **Core Method / Experimental Setup (`role="method"`)**: Architecture, protocol, dataset, or experimental design. Conceptual workflows (`is_schematic_not_data=true`) belong here — NOT on quantitative result slides.
4. **Key Quantitative Findings (`role="results"`)**: One primary claim per slide backed by exact numbers/units and verified empirical `Figure`/`Table` anchors (never schematic-only!).
5. **Comparison / Ablation / Mechanism (`role="results"` or `"analysis"`)**: Native editable tables (`table`) or side-by-side aspect-locked tiled figures (`figures`) comparing baselines and controls.
6. **Limitations, Scope & Takeaway (`role="limitations"` / `"conclusion"`)**: Honest boundary conditions, failure modes, uncertainty, and next steps.

Pace guideline: roughly 1–1.5 min per content slide (`~135` spoken words or CJK chars/min).

## 2. `slide_plan.json` Schema
```json
{
  "footer_text": "Institutional Seminar | Author et al.",
  "date_text": "2026-12",
  "hide_footer_on_cover": true,
  "slides": [
    {
      "slide_no": 1,
      "role": "cover",
      "layout_index": 0,
      "claim_title": "Short Paper Title",
      "subtitle": "Concise Subtitle",
      "authors": "Author A, Author B",
      "affiliation": "University / Lab",
      "paper_anchors": ["B001"],
      "speaker_notes": "Opening framing, talk goal, and transition into the research gap."
    },
    {
      "slide_no": 2,
      "role": "results",
      "layout_index": 1,
      "claim_title": "Single verifiable claim with key metric",
      "bullets": ["Concise point 1 (<= 140 chars)", "Concise point 2"],
      "figures": [
        {"image_path": "/app/work/ppt/extracted_media/fig1.png", "caption": "Figure 1: Concise caption."}
      ],
      "figure_table_refs": ["Figure 1"],
      "paper_anchors": ["B004"],
      "speaker_notes": "Spoken emphasis, measurement conditions, transition, and anticipated Q&A."
    }
  ]
}
```
Additional layout fields supported per slide:
- `left_bullets` + `right_bullets`: two-column comparison text.
- `figure_image` + `figure_caption`: single-figure shorthand.
- `table`: `{"caption": "Table 1: ...", "headers": [...], "rows": [[...]]}` rendered as a native editable PowerPoint table (`a:tbl`).

## 3. Typography, Contrast & Geometry Guardrails
- **Font Pairing**: Inherit template `major/minor` `latin` + East Asian (`a:ea`) fonts on every run.
- **Font Floor**: Cover title `28 pt`, content title `24 pt`, body `15–18 pt`, captions/footers/tables `>= 12 pt` (never crushed `< 12 pt`).
- **WCAG Contrast**: Titles `>= 3.0:1`, body/table cells `>= 4.5:1` against slide/header/zebra backgrounds.
- **Geometry Checks**: Canvas bounds (`5000 EMU` tol), vertical text-box overflow check (`est_h <= box_h * 1.18`, falling back `slide -> slideLayout -> slideMaster` for placeholder boxes), image aspect distortion `<= 5%`, 2D shape overlap check (`36000 EMU` tol), and non-cover title box consistency (`dx, dy <= 182880 EMU`).
- **Density**: `<= 5` bullets per content slide, `<= 140` chars per bullet; trim prose into scannable phrases.

## 4. Exception Matrix
| Condition | Behavior |
|---|---|
| Real template present, `python-pptx` missing/failing | Hard error (no silent synthetic OOXML fallback) |
| Encrypted PDF / scanned low-text PDF | Logged honestly in `warnings` & `source_records`; note in `uncertainty` |
| Missing `soffice` (LibreOffice) | Honest skip recorded in `render_verification` & `uncertainty` |
| Missing local theme font (`fc-list`) | Recorded in `font_availability.missing` & `uncertainty` |
| Schematic cited alone on `results` slide | Hard error (`rc=1`) |
| Unregistered `Figure`/`Table` ID or copy-pasted notes (`Jaccard > 0.85`) | Hard error (`rc=1`) |
