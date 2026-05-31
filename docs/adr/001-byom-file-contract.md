# ADR-001: BYOM File-Based Contract

**Status**: Accepted  
**Date**: 2026-05-24

## Context

The Data Science team owns the pricing ML models and runs them on their own infrastructure. We need a clean boundary between the MLOps platform (our responsibility) and model execution (their responsibility) that:

- Doesn't require coupling our orchestration to their compute
- Allows us to develop end-to-end before the real model exists
- Makes the Dummy-to-Real model swap a configuration change, not a code change

## Decision

The contract between the platform and the model is **strictly file-based** via ADLS Gen2:

- Platform writes: `input/{run_date}/data.parquet`
- Model reads that file, runs on their infrastructure, writes: `handoff/{run_id}/recommendations.parquet`
- Platform takes over from there

We will never invoke their code, run their containers, or manage their compute.

## Consequences

**Positive**:
- Clean separation of concerns; neither team blocks the other
- Dummy model mirrors the exact contract, enabling full end-to-end development
- ADF pipeline polls for the handoff file rather than triggering model execution

**Negative**:
- We can't get real-time feedback if the model crashes; we time out after 4 hours
- Schema mismatches are caught at the GX validation step, not before

## Dummy Model

`src/dummy_model/` reads the same input, returns the fixed pre-computed `masked_output_recommendations.csv` as Parquet. Its output schema defines the enforced contract (validated by `model_inputs.json` GX suite).
