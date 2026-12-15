# exp-plan-generate-refine

Source-grounded experimental plan generation, 3-version iterative refinement, exact resource/cost/schedule arithmetic, and prospective-contract auditing Skill (`challenge-cf1995b5`).

## Key Capabilities
- Extracts finite parameter domains, equipment specs, and organizer prospective resource/price/booking contracts from JSON/PDF/XLSX/CSV/MD inputs.
- Generates 3 distinct versioned candidate plans (`v1_baseline`, `v2_balanced_controls`, `v3_risk_hardened`) covering all 6 mandatory experimental design elements.
- Independently audits arithmetic totals, budget/schedule ceilings, finite parameter bounds, honest prospective-planning disclaimers, and Harbor `output_contract`.

## Quick Self-Test
```bash
python3 examples/self_test.py
```
