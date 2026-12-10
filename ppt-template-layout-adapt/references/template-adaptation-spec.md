# Academic Template Adaptation & Batch Consistency Rules (`ppt-710fbc72`)

## 1. Real Master & Placeholder Inheritance
- Every slide in the output deck must link via `slideLayout` to the specified template master instead of recreating flat blank slides.
- Match content roles (`Title`, `Agenda`, `Two-Column`, `Chart+Takeaway`, `Conclusion`) to real template placeholder indices.

## 2. Typography Scale, Canvas Bounds & Aspect-Ratio Lock
- **Minimum font floor**: Body >= 14 pt (hard rejection below 12 pt); maintain uniform title size and font family across slides `1..N`.
- **Canvas bounds**: Every shape bounding box (`x + cx`, `y + cy`) must remain strictly inside slide dimensions with clean margins.
- **Image aspect lock**: Scale figures proportionally using `min(box_w / img_w, box_h / img_h)` so ratio distortion never exceeds 5%.

## 3. Deck-Wide Uniformity & Render Parity
- Inspect ALL slides `1..N` identically (not only slides 1–3). When `soffice` is installed, export PDF/PNG and check for font substitution or clipped frames; when absent, record the exact check boundary in `uncertainty`.
