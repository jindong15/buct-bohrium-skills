# Diagram Arrow Semantics & Layout Reflow Rules (G02)

## 1. Arrowhead & Line-Style Preservation
- **Activation / Causal Flow (`->`)**: Crisp triangular arrowhead pointing unambiguously INTO the target node (`source -> target`).
- **Inhibition / Suppression (`-|`)**: Perpendicular T-bar end-cap cleanly abutting the target node (never morph into a standard pointed arrow).
- **Bidirectional / Equilibrium (`<->`)**: Distinct arrowheads at both endpoints.
- **Feedback / Secondary Loop (`dashed`)**: Dashed stroke routed along an outer lane (`outer_feedback_lane`) so it never collides with forward trunk arrows.

## 2. Horizontal <-> Vertical Reflow Rules
- **Top-to-Bottom (`vertical` / portrait)**: Root inputs / upstream triggers at top (`Layer 0`), downstream effectors / outputs at bottom (`Layer max`). Sibling nodes in the same layer share horizontal rows evenly centered.
- **Left-to-Right (`horizontal` / landscape)**: Upstream inputs at left (`Layer 0`), outputs at right.
- **Zero-Loss Rule**: Keep 100% of nodes, parenthetical labels, edge annotations, and connectors during reflow. Adjust whitespace/aspect ratio rather than pruning nodes.

## 3. Edge-by-Edge Audit Loop (`E01..En`)
For every edge in `edge_checklist.json`, verify visually in the generated image:
1. Source tail leaves the exact `from` box.
2. Arrowhead/T-bar touches the exact `to` box (especially corrected/reversed edges!).
3. Edge annotation sits cleanly alongside the segment without overlapping box borders.
