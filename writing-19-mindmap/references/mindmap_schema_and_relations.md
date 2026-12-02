# Mind Map JSON Schema & Allowed Relations (Writing 19)

1. **Tree Rules**: Exactly 1 root (`parent_id: null`), 3–7 Level-1 branches, depth `<= 5`, zero duplicate IDs or detached cycles.
2. **Epistemic Types**: Every non-root node MUST specify `epistemic_type` (`fact` | `summary` | `inference`) and `source_anchor`.
3. **Allowed Cross-Links**: `supports`, `contradicts`, `depends_on`, `causes`, `contrasts`, `cites`, `temporal_next`, `relates_to`.
4. **Compiled Outputs**: `mindmap.md` (Markmap), `mindmap.mmd` (Mermaid), `mindmap.opml` (XMind/FreeMind XML), and `mindmap_preview.svg` (visual preview).
