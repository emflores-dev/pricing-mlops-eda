# Verification — Confirming Everything Runs

How anyone (developer, reviewer, on-call) confirms the platform is healthy —
first **locally**, then **after deployment** to Azure, then by checking that a
**full pipeline run** completed correctly.

See [deployment.md](deployment.md) for how to get there, and
[architecture.md](architecture.md) for what each piece does.

---

## A. Local verification (no Azure needed)

The unit tests mock all Azure/DB calls, so this works on any machine with the
[README](../README.md) setup (Python 3.11 + unixODBC).

```bash
ruff format --check src/ tests/     # formatting
ruff check src/ tests/              # lint
mypy src/ --strict                  # types (data_quality included; functions excluded)
pytest tests/unit/                  # unit tests + 80% coverage gate
```

Expected: ruff clean, `mypy` "Success", and unit tests pass with coverage ≥ 80%.

**With the reference CSVs present**, also run the integration checks — these prove
the GX suites still validate the real data and the loader matches the CSV header:

```bash
INTEGRATION_TESTS=1 pytest tests/integration/ -v
```

Expected: `model_inputs` passes on the output CSV, `curated_features` has no
critical failures on the input CSV, and the loader's columns equal the CSV header.

| Check | Command | Pass condition |
|---|---|---|
| Format | `ruff format --check src/ tests/` | "… already formatted" |
| Lint | `ruff check src/ tests/` | "All checks passed!" |
| Types | `mypy src/ --strict` | "Success: no issues found" |
| Unit + coverage | `pytest tests/unit/` | all pass, coverage ≥ 80% |
| Suites vs real data | `INTEGRATION_TESTS=1 pytest tests/integration/` | all pass |

---

## B. Post-deployment smoke tests (Azure)

Run these right after [deployment.md](deployment.md). `RG=rg-pricing-mlops-dev`.

### B1. Infrastructure exists and outputs resolve

```bash
az deployment group show -g $RG -n main --query properties.outputs -o json
az resource list -g $RG -o table
```

Expect storage, two SQL servers + DBs, Key Vault, Function App, Log Analytics,
App Insights (and ADF if created).

### B2. SQL reachable and migrated

```bash
SRC=sql-pricing-source-dev-eastus2-001.database.windows.net
AUD=sql-pricing-audit-dev-eastus2-001.database.windows.net

# Migrations recorded?
sqlcmd -S "$SRC" -d pricing_source_db -G -Q "SELECT script_name FROM _migration_log;"
sqlcmd -S "$AUD" -d pricing_audit_db  -G -Q "SELECT script_name FROM _migration_log;"

# Source rows loaded? (expect ~234,354)
sqlcmd -S "$SRC" -d pricing_source_db -G -Q "SELECT COUNT(*) FROM pricing_transactions;"

# Audit tables present?
sqlcmd -S "$AUD" -d pricing_audit_db -G -Q \
  "SELECT name FROM sys.tables WHERE name IN
   ('model_run_log','model_output_snapshot_metadata','data_quality_log','drift_results');"
```

### B3. Storage containers and access

```bash
az storage container list --account-name stpricingdev001 --auth-mode login -o table
# Expect: input, curated, handoff, model-output-snapshot, baselines, data-docs
az storage blob list --account-name stpricingdev001 -c baselines --auth-mode login -o table
```

### B4. Function app healthy

```bash
az functionapp show -g $RG -n func-pricing-drift-dev-eastus2-001 \
  --query "{state:state, https:httpsOnly}" -o json
az functionapp function list -g $RG -n func-pricing-drift-dev-eastus2-001 -o table
```

Expect `state = Running` and the `drift_check` functions listed. Confirm the MI
can read Key Vault and the audit DB (App Insights → Failures shows no auth errors).

### B5. Drift function responds

The HTTP start is `POST /api/drift_check/start` (auth level *function* → needs a key).
With a `run_id`, `baseline_id`, and the two blob URIs (`adls://<container>/<path>`):

```bash
HOST=$(az functionapp show -g $RG -n func-pricing-drift-dev-eastus2-001 \
  --query defaultHostName -o tsv)
KEY=$(az functionapp keys list -g $RG -n func-pricing-drift-dev-eastus2-001 \
  --query functionKeys.default -o tsv)

curl -s -X POST "https://$HOST/api/drift_check/start?code=$KEY" \
  -H "Content-Type: application/json" \
  -d '{"run_id":"smoke-001","baseline_id":"<baseline_id>",
       "current_blob_uri":"adls://model-output-snapshot/<path>.parquet",
       "baseline_blob_uri":"adls://baselines/<baseline_id>/baseline.json"}'
```

Expect a Durable Functions status payload (HTTP 202 with `statusQueryGetUri`).
Poll that URI until `runtimeStatus = Completed`; the output carries the
`traffic_light`.

---

## C. End-to-end run check

Trigger `pricing_mlops_main` (Studio Debug, a trigger, or
`az datafactory pipeline create-run`). With `USE_DUMMY_MODEL=true` no external
model is required. Then confirm in the **audit DB** that the run is well-formed.

```mermaid
flowchart LR
    R["Trigger pipeline"] --> S1["model_run_log: STARTED"]
    S1 --> S2["data_quality_log: curated_features PASS"]
    S2 --> S3["model_output_snapshot_metadata: 1 row + hash"]
    S3 --> S4["data_quality_log: model_inputs PASS"]
    S4 --> S5["drift_results: traffic_light"]
    S5 --> S6["model_run_log: COMPLETED"]
```

Queries against `pricing_audit_db` (replace `@run` with your run_id):

```sql
-- 1. The run reached a terminal status (ideally COMPLETED)
SELECT run_id, status, started_at, finished_at
FROM model_run_log WHERE run_id = @run;

-- 2. Both suites ran and passed (passed = 1; failed_expectations empty)
SELECT suite_name, passed, evaluated_at
FROM data_quality_log WHERE run_id = @run ORDER BY evaluated_at;

-- 3. The snapshot was registered with a content hash
SELECT adls_path, content_hash, row_count
FROM model_output_snapshot_metadata WHERE run_id = @run;

-- 4. Drift was evaluated; inspect the traffic light and per-feature metrics
SELECT traffic_light, baseline_id, evaluated_at, per_feature_metrics
FROM drift_results WHERE run_id = @run;
```

### What "correct" looks like

| Signal | Healthy result |
|---|---|
| `model_run_log.status` | `COMPLETED` (or an explained `FAILED_*` with a matching `On*Fail` cause) |
| `data_quality_log` | one row per suite, `passed = 1`, no critical failures |
| `model_output_snapshot_metadata` | exactly one row per snapshot, non-null `content_hash` |
| `drift_results` | one row, `traffic_light` ∈ {GREEN, YELLOW, RED}, metrics reconstructable |
| No orphans | no `STARTED` row without a terminal status; every snapshot has a metadata row |
| App Insights | `run_id` present on traces; no auth/permission errors |

### Invariants to assert (any run)

- Every run has a `STARTED` row **before** any other work and exactly one terminal status.
- Every ADLS snapshot has a matching `model_output_snapshot_metadata` row.
- The same `run_id` appears in storage paths, every audit row, and App Insights traces.
- Audit tables are append-only — corrections add rows (`supersedes_id`), never updates/deletes.

---

## D. CI

On every push/PR, GitHub Actions runs the same gates (lint, types, unit tests +
coverage, SQL-injection/credential scan, Bicep build). A green CI badge means the
**local** verification in §A holds on a clean machine. The runner installs
`unixODBC` so `pyodbc` imports. CI does **not** exercise live Azure resources —
that is what §B and §C are for.
