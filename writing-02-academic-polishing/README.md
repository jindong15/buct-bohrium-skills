# Writing 02 — Academic Language Polishing Skill (v2)

Context-efficient, semantic-preserving academic polishing Skill for **BUCT Bohrium Campus Challenge · Period 1**.

## What Changed in v2
- **Automatic sentence alignment & word-level diffing (`--mode auto-diff`)**: Eliminates the v1 bottleneck where agents had to duplicate the entire manuscript 3× into JSON; writes `/app/output/polished_manuscript.md` once and auto-generates `auto_changelog.json` + Markdown diff table `change_log.md`.
- **Compact `inspect_digest.md`**: Highlights protected tokens, acronym issues, mixed US/UK spelling, inconsistent hyphenation (`photo-thermal` vs `photothermal`), and 11 academic Chinglish/translationese patterns in a compact digest.
- **Bidirectional hedge & causality protection**: Blocks correlation-to-causation promotion (`associated with` -> `causes`), warns on silent downward weakening, and enforces 100% numeric, inline math (`$...$`), citation, cross-ref, and negation invariance.

## Verification
```bash
python3 examples/self_test.py
```
