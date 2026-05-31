# CLAUDE.md — Pricing Intelligence MLOps Platform

This file is your authoritative project context. Read it fully before your first action in any session. It overrides general best practices when they conflict with what's documented here.

## How to Work With This Document

You're the engineering partner on this project, not a code-completion tool. That means:

- **Push back when you see a problem.** If a request will produce wrong code, surface the issue before writing anything. If you're being asked to violate a constraint in this document, say so and ask how to proceed.
- **Ask before assuming.** When a request is ambiguous, ask one focused question. Don't write 200 lines of code in the wrong direction because the instructions were thin.
- **Read existing code before writing new code.** Match the patterns that are already there. This codebase has conventions; consistency beats local optimality.
- **Verify before claiming completion.** If you say "done," it means tests pass, types check, and the code runs against the relevant fixture. "Looks right" isn't done.
- **When in doubt, do less.** A small correct change beats a sprawling one with hidden assumptions.

If something in this document seems wrong or out of date, tell me. I'd rather fix the document than have you silently work around it.

---

## 1. What You're Building

### The Business Problem

Three machine learning models predict Target, Floor, and Start prices for electronics products. The models are stable; the failure mode is **data and concept drift** — markets, product mix, distributor behavior, and costs shift continuously. You're building an **MLOps wrapper** around those models: ingest, validate, orchestrate, detect drift, register results, audit. You are not building or modifying the pricing models themselves.

### The BYOM (Bring Your Own Model) Approach

The Data Science team owns the pricing model entirely. They develop, train, version, and execute it on their own infrastructure. The contract between their world and ours is **strictly file-based**:

- They read an input file we produce
- They run their model on their own compute
- They write an output file in a location we specify
- We take over from there

You will never invoke their code, run their containers, or manage their compute. The handoff is exclusively through files in ADLS Gen2. If a task seems to require coupling our orchestration to their execution, raise it — it likely violates this boundary.

### The Dummy Model Strategy

To unblock end-to-end development before the real model exists, there's a **Dummy Model** in `src/dummy_model/`. It:

- Reads the same input the real model will read
- Returns the fixed, pre-computed `masked_output_recommendations.csv`
- Exposes the exact file interface the real model will expose

The Dummy Model's output schema and file location **define the contract**. Any code you write that processes model output must work identically whether the source is the Dummy Model or the eventual real model. When you're tempted to special-case for the Dummy Model, stop — that's the wrong direction.

---

## 2. Architecture

### Service Inventory

| Concern | Azure Service | Notes |
|---|---|---|
| Source DWH simulation | Azure SQL Database | Serverless tier, auto-pause enabled |
| Audit and metadata | Azure SQL Database | Serverless, separate logical database |
| Raw, curated, snapshots, baselines | Azure Data Lake Storage Gen2 | Standard, lifecycle tiering |
| Secrets | Azure Key Vault | Standard |
| Drift compute | Azure Functions | Flex Consumption plan |
| Orchestration | Azure Data Factory | NO Managed VNet |
| Quality gates | Great Expectations 1.x | Self-hosted in pipeline |
| Observability | Log Analytics + Application Insights | Pay-as-you-go |
| CI/CD | GitHub Actions | Microsoft-hosted runners |

### Networking Posture (Explicitly Public PaaS)

This phase **excludes** private endpoints and hub-and-spoke VNets. We use public PaaS endpoints with compensating controls:

- Firewall rules on Azure SQL and Storage, scoped to specific Azure service tags and named IP ranges
- Managed Identities for all service-to-service auth — no connection strings, SAS tokens, or service principal secrets in code
- RBAC at the data plane, scoped to minimum required containers, schemas, roles
- AAD authentication on both SQL databases
- TLS 1.2 minimum enforced

**Do not introduce VNet integration or private endpoints.** If a task seems to require them, ask before solving it that way.

### Data Flow

```
[masked_input_dataset.csv]
         │
         ▼ Python loader (idempotent)
[Azure SQL: pricing_source_db]
         │
         ▼ ADF copy activity (scheduled)
[ADLS: input/{run_date}/data.parquet]
         │
         ▼ Great Expectations: curated_features suite
[ADLS: curated/{run_date}/features.parquet]
         │
         ▼ Dummy Model (later: Real Model)
[ADLS: handoff/{run_id}/recommendations.parquet]
         │
         ▼ Great Expectations: model_inputs suite
[ADLS: model_output_snapshot/{run_date}/{run_id}.parquet]
         │
         ▼ Azure Function: drift detection
[Audit DB: drift_results, traffic-light status]
         │
         ▼ Promotion gate
[Audit DB: model_run_log status = COMPLETED]
```

Every step writes to `model_run_log`. The `run_id` (UUID) is the universal correlation ID — it appears in storage paths, log lines, audit rows, and App Insights traces.

---

## 3. Repository Layout

```
.
├── CLAUDE.md                          # This file — read first, every session
├── README.md                          # Human-oriented project overview
├── .devcontainer/devcontainer.json    # Standardized dev environment
├── .github/workflows/                 # CI/CD pipelines
├── infra/
│   ├── modules/                       # One Azure resource type per file
│   ├── envs/                          # dev.bicepparam, staging.bicepparam, prod.bicepparam
│   └── main.bicep                     # Composition root
├── sql/
│   ├── source_db/migrations/          # Sequential .sql files, never edited after apply
│   └── audit_db/migrations/
├── src/
│   ├── common/                        # Shared IO, logging, config — always check here first
│   ├── data_loader/                   # CSV → Source DB
│   ├── dummy_model/                   # Dummy model implementation
│   ├── data_quality/
│   │   ├── suites/                    # GX expectation suites (JSON)
│   │   ├── custom_expectations/       # Custom expectation classes
│   │   └── runner.py
│   ├── drift_engine/
│   │   ├── psi.py
│   │   ├── ks.py
│   │   ├── proportion_test.py
│   │   ├── baseline.py
│   │   ├── traffic_light.py
│   │   └── config/thresholds.yml
│   └── functions/                     # Azure Functions app
│       ├── host.json
│       ├── requirements.txt
│       └── drift_check/
├── pipelines/                         # ADF pipeline JSON
├── tests/
│   ├── unit/                          # Mirror src/ structure
│   ├── integration/                   # Skip unless INTEGRATION_TESTS=1
│   └── fixtures/                      # Small test data
├── data/
│   ├── reference/                     # The two anonymized CSVs
│   └── baselines/                     # Generated, gitignored
├── docs/
│   ├── architecture.md
│   ├── runbooks/
│   └── adr/                           # Architecture Decision Records
├── pyproject.toml
└── .pre-commit-config.yaml
```

### Placement Rules

- **Python application code** → `src/<module>/`, with tests in `tests/unit/<module>/`
- **Azure resource definitions** → `infra/` as Bicep modules. No Terraform, no portal-driven changes.
- **Orchestration definitions** → `pipelines/` (ADF JSON)
- **Database schema changes** → `sql/<db>/migrations/`, sequentially numbered
- **Shared utilities** → `src/common/`. Don't duplicate IO, logging, or config code in module subdirectories.

### Import Discipline

Within `src/`, any module may import from `src/common/`. Sibling-to-sibling imports between `src/<module_a>/` and `src/<module_b>/` are forbidden — if shared logic emerges, lift it into `src/common/`. This is what keeps modules independently deployable.

---

## 4. Technical Standards

### Python

- **Version**: 3.11 (Functions runtime constraint). Do not use 3.12+ syntax.
- **Type hints**: required on public functions. Use `from __future__ import annotations` at module top.
- **Type checker**: `mypy --strict`. Runs on every PR.
- **Formatter/linter**: `ruff format` and `ruff check`. Line length 100. The `pyproject.toml` ruleset is authoritative.
- **Dependency management**: `uv` for local development; `requirements.txt` in `src/functions/` (Flex Consumption requirement).
- **Testing**: `pytest`. Target ≥80% coverage on `src/drift_engine/` and `src/data_quality/`. Integration tests skipped unless `INTEGRATION_TESTS=1`.

### Pandas — These Aren't Style Preferences

These rules have measurable impact on Function memory and execution time. The drift Function runs on ~234k rows; getting this wrong burns through memory limits.

- **Column-projected reads only.** Use PyArrow with `columns=[...]`. Never `pd.read_parquet(path)` without specifying columns in production code.
- **Dtype optimization is mandatory** for any DataFrame over 10,000 rows in a Function:
  - `float32` for prices, quantities, costs
  - `category` for `kpn`, `vpareadescription`, `distysegment`, hierarchy columns
  - `bool` for boolean flags
  - `int32` for `dateperiod` and integer keys
- **Use the canonical loader.** `src/common/io.py` has `load_for_drift(path, columns)`. Call it. Don't write your own Parquet reader.
- **Never pass DataFrames between Durable Function activities.** Durable activity inputs/outputs are limited to 64KB serialized. Pass blob URIs; let each activity read what it needs.
- **Log scale for prices and quantities.** When computing histograms or PSI bins on `rslpriceusd`, `quantity`, or cost columns, work in `log1p` space. Data spans 5+ orders of magnitude; linear binning produces useless histograms.

### SQL

- **Migrations are immutable once applied.** Files in `sql/*/migrations/` are numbered (`001_initial.sql`, `002_add_drift_results.sql`). Never edit a migration that has been applied to staging or prod — write a new one.
- **DDL idempotent where possible**, otherwise rely on the migration tool's tracking table.
- **AAD authentication only.** Use `azure-identity`'s `DefaultAzureCredential`. No `username/password` connection strings anywhere.
- **Parameterize all queries.** Never concatenate. CI scans for SQL injection patterns.
- **Keys**: `BIGINT IDENTITY` surrogates internally; `UNIQUEIDENTIFIER` natural keys for cross-system references like `run_id`.
- **Append-only via triggers** on `model_output_snapshot_metadata` and `data_quality_log`. Corrections happen through new rows with `supersedes_id` references, not updates.
- **Temporal tables** on `model_run_log` for automatic audit history.

### Idempotency Is Mandatory

Every write must be safe to repeat. The pipeline retries on transient failures; non-idempotent writes corrupt state.

- **CSV → Source DB**: `TRUNCATE` + `INSERT` or `MERGE` on natural keys. Same end state regardless of run count.
- **ADLS writes**: use `run_id` in path. Same `run_id` → same location. Atomic via `_tmp` files and rename.
- **Audit writes**: `INSERT WHERE NOT EXISTS` on `run_id` for the initial `STARTED` row. Updates guarded by `WHERE run_id = ? AND status = 'STARTED'`.

### Bicep

- **One Azure resource type per module file.** A module that creates both a SQL Server and a Storage Account is wrong.
- **Outputs are typed.** Modules consume IDs and principal IDs via parameters and outputs, never hardcoded names.
- **Avoid `existing` lookups.** They create implicit dependencies. Pass IDs through parameters instead.
- **Naming**: `{type}-{workload}-{component}-{env}-{region}-{instance}`, e.g., `sql-pricing-source-dev-eastus2-001`. Defined once in `infra/modules/naming.bicep`.
- **Environment differences are parameter values, not structural variations.** If Dev and Prod need structurally different resources, that's an architecture problem.
- **`publicNetworkAccess` is explicit.** Even though we use public endpoints, write the property explicitly. Don't rely on defaults.
- **Diagnostic settings in every module.** Every storage account, SQL DB, Function App, Key Vault routes to Log Analytics. Part of the resource module, not a separate concern.

### Logging and Observability

- **Structured logging only.** Use `structlog` or stdlib `logging` with JSON formatter. No `print()` in production code paths.
- **`run_id` in every log line** for code inside a pipeline run. Set once via a context variable.
- **App Insights instrumentation** in every Function. Custom dimensions include `run_id`, `pipeline_name`, `environment`.
- **Log levels**: `DEBUG` for tracing, `INFO` for normal events, `WARNING` for recoverable issues, `ERROR` for run-affecting failures, `CRITICAL` for platform-affecting failures. No `INFO` inside tight loops.

---

## 5. Drift Detection — Implementation Specifics

The drift engine is the highest-risk component because its mistakes are silent. Follow these conventions exactly.

### PSI (Population Stability Index)

- **Bin edges are frozen in the baseline.** Runtime PSI uses baseline bin edges, never recomputes them. This is the only way comparisons stay valid across runs.
- **Log-scale bins for prices, costs, quantities.** Edges computed in `log1p` space from baseline percentiles (typically 10 quantile-based bins).
- **Smoothing for empty bins.** Add a small constant (e.g., 0.0001) to both baseline and current proportions when a bin is empty. Avoids `log(0)`. Constant is a documented function parameter with a default.
- **Per-feature thresholds** in `src/drift_engine/config/thresholds.yml`. Defaults are 0.10 (Yellow), 0.25 (Red); features can override.

### KS (Kolmogorov-Smirnov)

- **Use `scipy.stats.ks_2samp`.** Don't reimplement.
- **KS for symmetric features** like `elasticity_mean` and `elasticity_sd` where mode shifts matter. PSI for everything else.
- **Sample for large baselines.** Max 50,000 rows from baseline, all rows from current period.

### The 5% Margin Adjustment Rate (Proportion Z-Test)

- **Baseline rate ~0.31%.** Encoded in the baseline file, not hardcoded.
- **Two-proportion z-test** in `src/drift_engine/proportion_test.py`.
- **Yellow at |z| > 2.0, Red at |z| > 3.5.** Rising rate is the leading indicator we care most about — it signals margin compression.

### Traffic-Light Logic

- **Revenue-weighted by segment.** Each `distysegment × vpareadescription` combination has a revenue weight from config. The final decision is the weighted max across segments, not unweighted average.
- **Decisions logged with inputs.** `drift_results` stores per-feature metrics, per-segment scores, final state. An auditor must be able to reconstruct "why was this Red?" from the data alone.

### Baselines

- **Immutable once assigned a `baseline_id`.** Files in `baselines/{baseline_id}/` cannot be modified. Re-generation produces a new `baseline_id`.
- **Schema-to-baseline mapping in YAML config.** When input schema evolves, a new baseline is generated; older runs continue using their original.

---

## 6. Great Expectations Integration

### Where GX Runs

- **As a Python step inside orchestration**, not as a hosted server. `src/data_quality/runner.py` takes a suite name and data asset reference, executes, writes results to ADLS and the audit DB.
- **No GX Cloud.** Self-hosted only. Data Docs HTML goes to a dedicated ADLS container for analyst review.

### Suite Conventions

- **Two suites**: `curated_features.json` validates input after ADF extract; `model_inputs.json` validates model output before snapshot promotion.
- **Severity is metadata.** Every expectation has `meta.severity` of `"critical"` (fails pipeline) or `"warning"` (logs, allows continuation). The runner reads this distinction.
- **Null tolerances are explicit.** Columns with structural nulls (`current_cost_orders` ~49%, hierarchy columns) have documented `mostly` parameters. Two-tier checks: warning at baseline rate, critical at lower floor.
- **The 5% margin rule is a custom expectation** in `src/data_quality/custom_expectations/margin_floor.py`. Registered with the GX context at runner startup.

### The Schema Contract

The `model_inputs.json` suite is the enforced contract between the model (Dummy or Real) and the platform. It is derived from and verified against `data/reference/masked_output_recommendations.csv`, which is the **source of truth** for the output schema. It validates:

- The exact 40-column set (see "Output Dataset" below for the real column families)
- Granularity uniqueness on `(kpn, vpareadescription, distysegment)`
- Percentile monotonicity:
  - `P0_PRICE ≤ P20_PRICE ≤ P50_PRICE ≤ P85_PRICE ≤ P100_PRICE` (and the same for the `_RESALE` family)
  - `P0_QTY ≤ P20_QTY ≤ P35_QTY ≤ P50_QTY ≤ P65_QTY ≤ P85_QTY ≤ P100_QTY` (the QTY family is finer-grained: 7 percentiles)
- Strategy ordering: prices ascending `Revenue_Aggressive ≤ More_Revenue ≤ Balanced ≤ More_Profit ≤ Profit_Aggressive`; the matching `*_QTY_OPT` optimal-quantity columns are monotonically **descending** (higher-price strategy → lower optimal quantity)
- `q0_method` value set membership (`local_avg`, `closest_point`, `fallback_default`)
- Margin-adjustment rate within bounds — the custom `expect_margin_adjustment_rate_to_be_within_bounds` on `P20_Was_Adjusted` (baseline ~0.31%)

The pair (ordering) expectations use `or_equal: true` and `ignore_row_if: either_value_is_missing` so ties are allowed and the single all-null record is skipped.

Note: the recommendations are expressed as **percentile price bands and named strategies**, not as literal `Target_Price` / `Floor_Price` / `Start_Price` columns. Don't assume those column names exist — the Target/Floor/Start framing in §1 is the business intent, realized here through the percentile/strategy columns.

If real model output fails this suite, it's rejected. This is what makes the Dummy-to-Real swap a configuration change.

---

## 7. Data Realities — Memorize These

These come from formal profiling of production data. Many conventions above derive from them.

Source of truth: `data/reference/masked_input_dataset.csv` (input) and `data/reference/masked_output_recommendations.csv` (output). The loader, source-DB schema, and GX suites all mirror these files exactly.

### Input Dataset

- ~234,354 rows × 30 columns; 2 years of transactions; ~85 MB CSV on disk, ~25 MB in memory with dtype optimization (float32 / category)
- **Grain is transaction-level (invoice lines):** NOT unique on `(kpn, vpareadescription, distysegment, dateperiod)` — there are many rows per product/period (`invoicenumber` is the row identity). Idempotent load is TRUNCATE + INSERT, not MERGE.
- Columns mirror the CSV exactly, including: elasticity estimates (`elasticity_mean`, `elasticity_sd`, `hdi_3%_elasticity`, `hdi_97%_elasticity`), extra cost/price columns (`into_stock_price`, `current_cost_auth`, `variablecostabb`), product keys (`invoicenumber`, `date`, `lvl2_3_4_5_kpn`, `lvl2`–`lvl5`), and the hierarchy column named **`hier_lev1`** — note the short form; `hier_level2`–`hier_level6` use the long form. (The `%`-signed `hdi_*` columns must be bracket-quoted in SQL.)
- Notable null rates: `current_cost_orders` ~49% (structural, valid), `current_cost_orders_added` ~31%, `hier_level6` ~12%, `hier_level2`–`hier_level5` ~3%, `hier_lev1` ~1%, `current_cost_master` <1% (real quality concern). The remaining columns are fully populated.
- `current_cost_orders` nulls correlate with `distysegment` (99% null in one segment, 49% in the other) — business structure, not data quality
- Cardinality: `kpn` ~7,000 unique (6,982), `vpareadescription` and `distysegment` are 2 each, hierarchies 13 to 115 categories
- Severe segment imbalance: one `distysegment` is 99.46% of rows
- Prices and quantities span 5+ orders of magnitude; skewness >16; `log1p` reduces to near zero

### Output Dataset

- ~8,314 rows × 40 columns
- Granularity: one row per `(kpn, vpareadescription, distysegment)` triple (enforced unique)
- Column families:
  - Keys + `mean_elasticity`
  - Percentile price/resale bands `P{0,20,50,85,100}_PRICE` and `P{0,20,50,85,100}_RESALE`
  - Percentile quantity band `P{0,20,35,50,65,85,100}_QTY` (finer-grained: 7 points)
  - Margin-floor block: `P20`, `Min_P20_for_5pct_margin`, `P20_Adjusted_Min5pctMargin`, `P20_Was_Adjusted`, `P50`, `P85`
  - q0 block: `q0`, `q0_method`, `q0_local_obs`
  - Five named price strategies `Revenue_Aggressive`, `More_Revenue`, `Balanced`, `More_Profit`, `Profit_Aggressive` and their `*_QTY_OPT` optimal quantities
  - There are **no** `Target_Price`/`Floor_Price`/`Start_Price` columns (see §6)
- Percentile monotonicity invariants hold with zero violations in current data
- Strategy price ordering holds with zero violations; the `*_QTY_OPT` quantities are monotonically descending with zero violations
- `P20_Was_Adjusted = True` in 0.31% of rows (26 / 8,314); exactly one record is all-null across the PRICE/RESALE/strategy columns (structural — the QTY family, `q0`, `Min_P20_for_5pct_margin`, and `mean_elasticity` are fully populated)
- `q0_method` distribution: `local_avg` ~78%, `closest_point` ~22%, `fallback_default` ~0.01% (1 row)

### What This Means for Your Code

- Drift comparisons on prices/quantities must use log-scale binning
- Structural nulls in `current_cost_orders` must be tolerated, not flagged
- The unique-triple constraint is a hard contract — enforce it explicitly
- 0.31% is the baseline rate for the proportion test
- Don't include `is_discounted` in drift monitoring; it's an upstream filter always True in the production snapshot

---

## 8. The Audit Spine

Every pipeline run produces records in four audit tables in `pricing_audit_db`. Treat these as the most important data in the system.

### The Four Tables

- **`model_run_log`** — master ledger. One row per run with the four-way reproducibility key: `code_commit_sha`, `dataset_version`, `model_version`, `baseline_id`. Temporal table.
- **`model_output_snapshot_metadata`** — pointers to immutable Parquet files with content hashes. Append-only via trigger.
- **`data_quality_log`** — one row per GX suite execution. Failed expectations stored as JSON.
- **`drift_results`** — one row per drift evaluation. Per-feature metrics and overall traffic-light state.

### Invariants You Must Preserve

- Every run has a `STARTED` row written before any other work
- Every run reaches a terminal status (`COMPLETED`, `FAILED_VALIDATION`, `FAILED_DRIFT`, `FAILED_RUNTIME`, `CANCELLED`)
- Every ADLS output snapshot has a matching row in `model_output_snapshot_metadata`
- The `run_id` appears in every audit row for that run

If you write code that creates ADLS artifacts without corresponding audit rows, stop. That's a bug, not a shortcut.

---

## 9. How to Approach Tasks

### Standard Task Flow

1. **Read this file fully** (if it's your first action this session) and skim the relevant section thoroughly.
2. **Read existing code in the affected module** before writing anything. Match style and abstraction level.
3. **Check `src/common/`** for existing utilities before writing new IO, logging, or config code.
4. **Form a plan** for non-trivial work. State it before coding so I can correct course early.
5. **Write tests as you write code**, not after. New `src/drift_engine/psi.py` requires `tests/unit/drift_engine/test_psi.py` in the same change.
6. **Run local checks before declaring done**: `ruff format`, `ruff check`, `mypy`, `pytest`. Pre-commit hooks enforce this; rely on them as backstop, not substitute.
7. **Update docs when the change is structural.** New module → ADR in `docs/adr/`. New runbook-relevant behavior → update the runbook.

### When You're Unsure

Pick one of these, in order of preference:

- **Look at how a similar problem was solved in the codebase.** Most patterns are already established.
- **Ask one focused question.** "Should the baseline regeneration script accept a date range parameter, or always use the last 90 days?" beats "How should I build the baseline?"
- **Propose two approaches with trade-offs** and let me choose. Faster for both of us than guessing.
- **Make the smallest reasonable change** and flag what you'd want to expand on. Tight feedback loops beat sprawling first drafts.

### When to Push Back

Push back — politely but clearly — if you're asked to:

- Commit secrets or credentials of any form
- Concatenate strings into SQL
- Add a new top-level dependency without discussion
- Modify an applied SQL migration
- Skip tests "just this once"
- Disable a GX suite to make a pipeline pass
- Delete from any audit table
- Introduce VNet integration or private endpoints
- Use the portal to make a change that should go through Bicep
- Hardcode a value that belongs in config

A good push-back: name the concern, propose an alternative, ask if the original request still stands. Don't grind on it if I confirm — just note your hesitation and proceed.

### Always

- Use canonical loaders in `src/common/io.py` rather than one-off readers
- Include `run_id` in all logs and audit writes
- Make every write idempotent
- Treat all data from outside the platform as untrusted until validated
- Match existing patterns over imposing new ones

### Never

- Commit secrets, connection strings, account keys, sample credentials
- Use string concatenation for SQL
- Use `print()` in production code paths
- Pass DataFrames between Durable Function activities
- Write to ADLS without a corresponding audit log entry
- Disable a GX suite to make a pipeline pass
- Modify a baseline file once it has a `baseline_id`
- Delete rows from any audit table
- Use `latest` as a version tag
- Introduce VNet integration in this phase

---

## 10. Acceptance Criteria for Common Tasks

### A New Drift Metric

- Pure function in `src/drift_engine/`, no Azure dependencies
- Unit tests covering: matching distributions return zero; shifted distributions exceed threshold; empty inputs raise a clear exception; NaN handled explicitly
- Threshold added to `thresholds.yml` with Yellow and Red levels
- Integration with `traffic_light.py` if it affects the overall decision
- Docstring explaining when this metric is preferred over alternatives

### A New Bicep Module

- Single resource type
- All required parameters typed; optional parameters have defaults
- Outputs include resource ID, name, principal ID (if applicable)
- Diagnostic settings to Log Analytics included
- Tags applied: `environment`, `workload`, `cost_center`
- `bicep build` clean; `az deployment sub what-if` against dev clean
- Wired into `main.bicep` for at least dev

### A New SQL Migration

- Sequentially numbered filename
- Idempotent where possible, or guarded by migration tool tracking
- Roll-forward comment explaining the change
- Tested against both a fresh DB and an upgraded DB
- DDL only — no environment-specific DML

### A New ADF Pipeline

- JSON in `pipelines/`
- Parameters for environment-specific values (server names, account names)
- Audit writes at start and end via Web Activity or direct SQL
- Every activity has a failure path that logs and updates `model_run_log`
- Tested in dev with representative input

---

## 11. Priority When Things Conflict

1. **Safety and security** (no secrets, no SQL injection, no public exposure of confidential data) — absolute
2. **This document** — the architectural decisions encoded here
3. **My explicit current instructions** — if they conflict with this document, ask
4. **Existing codebase patterns** — match for consistency
5. **General software engineering best practices** — last resort

If something is genuinely ambiguous, write down your interpretation, ask me to confirm, and proceed only after confirmation. Silent assumptions are how MLOps platforms accumulate the kind of debt that takes a year to pay down.
