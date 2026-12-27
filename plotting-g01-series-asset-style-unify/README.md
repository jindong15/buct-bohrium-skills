# G01 Scientific Figure Series Asset & Style Unification (`plotting-g01-series-asset-style-unify` v3)

Anchor-First visual style & canonical asset unification Skill for **Bohrium Playground · 2026-12** (`challenge-c6011c12`, *G01｜系列图的素材与风格统一*).

## Highlights
- **Auto-Classification & Reference Palette Sampling (`scripts/inspect_case.py` v3)**: Separates canonical assets, reference style images, and source figures; inspects SVG structure/node counts; samples raster `bg_hex` + dominant chromatic colors.
- **Data-Driven Style Bible & Incremental Reuse (`scripts/build_style_registry.py` v3)**: Merges `explicit rules > sampled reference palette > defaults` into `style_config.json`, `asset_mapping.json`, and structured multimodal prompts (`--add-figure-json` for Figure N+1).
- **Rich Modular `<defs>` SVG+PNG Renderer (`scripts/render_series_svg.py` v3)**: 14 scientific icons, safe external SVG/raster asset inlining, visual object counts, non-overlapping multi-row/grid/zone layouts, CJK+Latin `<tspan>` wrapping, Bezier edge routing (`activation`/`inhibition`/`bidirectional`), legend strip, and `--figure-id` incremental updates.
- **Cross-Series Auditor & Contact Sheet (`scripts/audit_series.py` v3)**: Checks SVG fonts, chromatic palette compliance, 2D node overlaps, node counts, raster border RGB delta & hue-histogram similarity, builds `series_contact_sheet.png`, supports `--sync-result` and `--md-report-out`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
