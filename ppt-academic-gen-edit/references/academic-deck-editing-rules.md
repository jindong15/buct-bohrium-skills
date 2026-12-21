# Academic Deck Generation, Surgical Editing & Rollback Rules (`ppt-6ad93034` v3)

## 1. Narrative Structuring by Audience
- **Research Group Meeting / Mid-Term Report**: Problem -> Key Bottleneck -> Method Design -> Experimental Comparison (with error bars/p-values) -> Failure Cases & Next Steps.
- **Defense / Review Talk**: Core Contribution Slide after Intro, clean Method Flowchart + Native Table/Ablation Slide, Explicit Limitations & Future Scope.

## 2. True Surgical Edit & Rollback Protocol (`mode="edit"`)
- `keep`: leave untouched verbatim; post-save check confirms exact text & notes match (`untouched_verified: true`).
- `edit`: modify ONLY targeted slide; replace old `<p:pic>` elements when inserting new visuals to avoid overlapping images.
- `remove`: delete slides in descending original index order and clean dangling `p14:sectionLst` references.
- `add`: append new slides inheriting existing `slide_layouts[layout_index]` and strip empty unused placeholders.
- Always record `starting_deck_sha256`, `rollback_backup_path`, `before_title`, `after_title`, `before_bullet_count`, `after_bullet_count`, `change_status`, `untouched_verified`, and `reason` in `slide_diff.json`.

## 3. `slide_plan.json` Schema (Generate or Edit)
- Top-level: `mode` (`"generate"` or `"edit"`), optional `footer_text`, `date_text`, `hide_footer_on_cover`, and `slides[]`.
- Per-slide: `slide_no`, `action` (`keep`/`edit`/`add`/`remove`), `role` (`cover`/`method`/`results`/`limitations`), `layout_index`, `claim_title`, `bullets[]` (or `left_bullets[]` + `right_bullets[]`), optional `figure_image` + `figure_caption` OR `figures[]` (tiled aspect-locked), optional `table` (`{"caption", "headers", "rows"}` rendered as native `a:tbl`), `figure_table_refs[]`, `paper_anchors[]`, `speaker_notes` (`>= 20` chars, `Jaccard <= 0.85`), `edit_reason` / `rollback_note`.

## 4. Hard-Gate QA Checks
- Zero silent synthetic fallback when a real template or starting deck exists.
- `slide_size` parity, canvas bounds (`5000 EMU` tol), font floor (`>= 12 pt`), vertical text-box overflow (`slide -> slideLayout -> slideMaster` box fallback), image aspect distortion (`<= 5%`), 2D shape overlap (`36000 EMU` tol).
- Zero fabricated `Figure`/`Table` IDs; hard-block `role="results"` citing ONLY schematic figure(s); enforce `exact_slides`/`min_slides`/`max_slides`/`slide_limit`.
- Honest logging when `soffice` or local theme fonts are unavailable.
