# Fidelity Rewrite & Hard-Error Prevention Rules (`ai-e194e609`)

## 1. Zero-Tolerance Research-State Invariance
| Source State in Manuscript | Prohibited Rewrite Distortion | Correct Preservation |
|---|---|---|
| Conceptual scheme / planned test (*"拟验证"*, *"concept design"*) | Writing *"was tested"*, *"verified"*, *"completed"* | Keep prospective framing (*"proposed to verify"*) |
| Unstarted / pending freeze (*"未开展"*, *"to be frozen"*) | Implying acceptance threshold already met | Explicitly state pending freeze / unstarted status (or keep verbatim if already clear) |
| Constructed example / illustrative case | Treating synthetic example as empirical cohort data | Label clearly as an illustrative / constructed example |
| Participant self-report vs observed interaction | Merging self-reported perceptions into objective transcript counts | Preserve attribution distinction |

## 2. Genuine Improvement Checklist
- Strip empty openers (*"It is worth mentioning that..."*) and repetitive restatement;
- Merge fragmented tautologies into direct proposition + condition + citation;
- Match terminology, tone, and language (ZH vs EN) cleanly to manuscript genre;
- Output verbatim-ready `replacement_text` + traceable `fidelity_checklist`.
