# Academic Template Adaptation & Batch Consistency Rules (`ppt-710fbc72` — v3)

## 1. Real Master, Layout & Placeholder Inheritance
- Disambiguate template `.pptx` vs starting `.pptx` via `case.json`/`task.md`, filename cues, and layout-to-content ratios.
- Clear sample slides cleanly (including `p14:sectionLst` references) without dropping master/layout/theme parts.
- Map slide roles (`cover`, `section`, `content`, `two_column`, `picture_caption`) to real `slideLayout` indices and match placeholders strictly by `placeholder_format.type` (`title`/`ctrTitle`, `subtitle`, `body`/`obj`/`pic`, `ftr`, `sldNum`, `dt`).
- Strip unused content placeholders after populating each slide so zero `"Click to add text"` ghost shapes remain.

## 2. Typography, Latin+CJK Pairing & WCAG Contrast
- **Font floor & hierarchy**: Cover title ~`28 pt`, slide titles ~`24 pt`, subtitle ~`18 pt`, body `15–16 pt`, captions/tables/footers `>= 12 pt` (hard rejection below `12 pt`).
- **Latin + CJK (`a:ea`) pairing**: Write both `<a:latin>` and `<a:ea>` typefaces on every run using template `majorFont`/`minorFont` (fallback `Microsoft YaHei` when `ea` is omitted) and flag missing local fonts via `fc-list`.
- **Contrast**: Check WCAG relative luminance against `master_background` / `lt1` (`>= 4.5:1` for body, `>= 3.0:1` for titles) and select high-contrast theme foreground colors automatically.

## 3. Canvas Bounds, 2D Overlap, Aspect Lock & Tables
- **Bounds & 2D overlap**: Keep every shape, picture, and table inside `slide_size`, with zero 2D shape-to-shape intersections (`overlap <= 36000 EMU`) and zero vertical text-box overflow.
- **Deck-wide consistency (`2..N`)**: Maintain uniform title font family and consistent title box `(x, y)` coordinates across non-cover slides (`dx, dy <= 182880 EMU`).
- **Images & Multi-Figure Tiling**: Fit via `min(box_w / img_w, box_h / img_h)` so ratio distortion never exceeds `5%`; tile multiple figures with uniform gutters and `12 pt` captions.
- **Native Tables**: Use `add_table` with template `accent1`/`dk2` header styling, zebra rows, `word_wrap=True`, and `>= 12 pt` text.

## 4. Before-vs-After Provenance & Render Parity
- Record starting-deck `baseline_issues` (`<12 pt` text, overflow, mixed fonts, stretched images, missing notes) and verify post-adaptation resolution in `adaptation_report.md` and `result.json`.
- When `soffice` is installed, export PDF + PNG previews, check `pdf_page_count == slide_count`, inspect embedded PDF fonts, and scan PNGs for blank pages; when absent, record the exact boundary in `uncertainty`.
