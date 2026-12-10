# Constrained Parameter Optimization Rules (`challenge-ec02b694`)

## 1. Finite Domains & Hard Constraints
- Represent every experimental factor explicitly: `(name, unit, min..max, step or allowed_values)`.
- Separate **hard bounds** (equipment temperature ceiling, pressure rating, reagent stability, budget/machine-hour caps) from **soft targets** (target conversion, selectivity, throughput). Never cross a hard bound silently.

## 2. Constructing 3 Versioned Candidate Plans
- **`v1` (Conservative / Screening)**: Low cost, minimum replicates, wide feasible spacing to probe safety & baseline variance well below budget ceiling.
- **`v2` (Balanced Pareto)**: Optimal cost-vs-information ratio inside budget/booking cap using fractional factorial or sequential refinement around promising factors.
- **`v3` (High-Resolution / Sensitivity Probe)**: Tighter step or extra confirmation replicates maximizing estimation confidence while respecting hard caps.

## 3. Epistemic & Safety Boundaries
- Compute all costs/hours with Python (`runs * per_run_cost + hours * hourly_rate + fixed_cost`).
- State clearly that proposed parameters, resource estimates, and expected response intervals are prospective planning estimates pending lab EHS approval, calibration, and actual booking confirmation.
