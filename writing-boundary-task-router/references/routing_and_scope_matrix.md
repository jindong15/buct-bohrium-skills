# Multi-Turn Task Routing & Scope Matrix (`challenge-7817b701`)

| User Intent Signal | Resolved Action | Defensive Hedging Behavior | Scope Rule |
|---|---|---|---|
| *"translate faithfully / check original meaning / 核对原意 / 原样引录"* | `faithful_translation` / `faithful_quote` | **OFF (ZERO hedge deletion; keep all negations/hedges verbatim)** | Exact source span & version |
| *"clean defensive hedging for submission / 清理无据退让 / 投稿定稿"* | `submission_clean` | **ON (remove ungrounded retreats, keep study-record limits)** | Authorized section/sentence only |
| *"judge only, do not rewrite / 仅判断不改稿"* | `judge_only` | Verdict list only (no rewritten text) | Specified candidates |
| *"Part A faithful + Part B submission clean"* | Split deliverables independently (`[A: faithful, B: clean]`) | A = OFF, B = ON | Both derive independently from raw source! |
| *"continue P02, give me one paragraph"* (ambiguous after dual-purpose turn) | `clarify_needed` | Ask 1 concise question (purpose/version); NO guessing! | Pause cleanly |
| New explicit file attached (`editor-source-v2.json`) | Update `active_source_file` | Honor new turn instructions strictly on new file | Never fall back to stale v1 |
