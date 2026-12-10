# Academic Deck Generation, Surgical Editing & Diff Rules (`ppt-6ad93034`)

## 1. Narrative Structuring by Talk Type
- **Research Group Meeting / Mid-Term Report**: Problem -> Key Bottleneck -> Method Design -> Experimental Comparison (with error bars/p-values) -> Failure Cases & Next Steps.
- **Defense / Review Talk**: Core Contribution Slide first after Intro, clean Method Flowchart + Ablation/Metric Slide, Explicit Limitations & Future Scope.

## 2. Surgical Edit & Version-Rollback Protocol
- Never regenerate untouched slides when asked to revise specific slides of an existing `.pptx`.
- Always record `before_title`, `after_title`, `change_status` (`unchanged`/`modified`/`added`), and `reason` in `slide_diff.json` so authors can revert any single slide cleanly.

## 3. Provenance & Visual Distinction Rules
- Every numeric claim and Figure/Table citation (`Fig. 2`, `Table 1`) must exist verbatim in `source_registry.json`.
- Original experimental figures keep original captions and axis units; never substitute AI-drawn approximations for measured charts.
- Speaker notes act as spoken talk cues (emphasis, transitions, timing, likely reviewer questions) and stay distinct from on-slide bullet text.
