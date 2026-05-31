# Runbook: Pipeline Failure Response

## Scope

Covers all terminal failure states in `model_run_log`: `FAILED_VALIDATION`, `FAILED_DRIFT`, `FAILED_RUNTIME`, `CANCELLED`.

## Step 1: Identify the failing run

```sql
-- Find recent failures
SELECT run_id, pipeline_name, status, started_at, finished_at, error_message
FROM model_run_log
WHERE status NOT IN ('COMPLETED', 'STARTED')
ORDER BY started_at DESC;
```

## Step 2: Check GX validation failures

```sql
SELECT dql.suite_name, dql.passed, dql.failed_expectations, dql.evaluated_at
FROM data_quality_log dql
WHERE dql.run_id = '<your-run-id>'
ORDER BY evaluated_at;
```

The `failed_expectations` column is a JSON array. Each entry has:
- `expectation_type`: which check failed
- `severity`: `critical` (pipeline-blocking) or `warning`
- `observed`: the actual value that failed

## Step 3: Check drift results

```sql
SELECT traffic_light, per_feature_metrics, per_segment_scores, evaluated_at
FROM drift_results
WHERE run_id = '<your-run-id>';
```

Parse `per_feature_metrics` to see which features drove the RED/YELLOW signal.

## Step 4: Reproduce locally

1. Download the failing snapshot:
   `az storage blob download --account-name <adls> --container-name model-output-snapshot --name <path>`
2. Run the GX suite locally:
   ```python
   from src.data_quality.runner import run_suite
   # Load the parquet, run the suite with a mock audit conn
   ```

## Step 5: Re-run or cancel

- Fix the upstream issue (data quality, model output)
- Re-run with a new `run_id` (never reuse run IDs)
- The STARTED row for the failed run stays in the log — do not delete it

## Never

- Delete rows from `model_run_log`, `data_quality_log`, or `drift_results`
- Disable a GX suite to make a pipeline pass
- Modify a baseline file to change thresholds without generating a new `baseline_id`
