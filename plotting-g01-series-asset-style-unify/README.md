# Series Figure Asset Reuse & Style Unification (`plotting-g01-series-asset-style-unify` v4)

Multi-figure scientific series asset reuse and visual style unification Skill for **Bohrium Playground · 2026-12** (`challenge-c6011c12`, *G01｜系列图的素材与风格统一*).

## Highlights (v4)
- **Anchor-First Multimodal Style Lock (`scripts/build_style_registry.py` v4)**: Strengthened `[STYLE_BIBLE_LOCK]` with explicit consistency directive alongside exact icon/count mapping and Figure `N+1` incremental reuse.
- **Journal-Grade Modular `<defs>` SVG+PNG (`scripts/render_series_svg.py` v4)**: 14 scientific icons, external SVG/raster asset inlining, exact visual mini-icon counts, multi-row/zone/Bezier layout, CJK wrapping, and rounded `panel_label` badges.
- **Merge-Safe Audit & Non-Blocking Drift Warnings (`scripts/audit_series.py` v4)**: Blocks fatal XML, overlap, node-count, orientation, font, and contract defects; surfaces heuristic background RGB delta (`> 75`) and off-palette ratio (`> 35%`) as non-blocking `warnings` so accurate multimodal outputs are never falsely rejected.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
