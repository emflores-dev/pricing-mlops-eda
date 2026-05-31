# ADR-003: PSI Bin Edges Are Frozen in the Baseline

**Status**: Accepted  
**Date**: 2026-05-24

## Context

PSI (Population Stability Index) requires binning both the baseline and current distributions. If bin edges are recomputed from current-period data on each run, comparisons across runs become meaningless — you're comparing populations using different rulers.

## Decision

Bin edges are **computed once from the baseline dataset** and stored in `baselines/{baseline_id}/baseline.json`. At runtime, PSI uses the stored edges unchanged.

- `compute_bin_edges()` in `psi.py` is called only during baseline generation
- `compute_psi()` takes `bin_edges` as a required parameter and never recomputes them
- Baselines are immutable once they have a `baseline_id`

## Consequences

**Positive**:
- PSI values are comparable across all runs that share a baseline
- Auditors can reproduce any drift decision from the stored baseline
- Bin edge logic is tested once, not per-run

**Negative**:
- When the input schema changes, a new baseline must be generated (new `baseline_id`)
- Bin edges computed from a short baseline may poorly represent the full population

## Schema Evolution

`thresholds.yml` maps schema versions to baseline IDs. When the input schema evolves, generate a new baseline and update the mapping. Older runs continue using their original baseline.
