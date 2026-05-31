# Architecture — Pricing Intelligence MLOps Platform

How the whole system fits together: what each component does, how data flows
through it, how a run is tracked, and how drift is decided. Diagrams are
[Mermaid](https://mermaid.js.org/) (rendered by GitHub and most Markdown viewers).

- For **deploying** this to Azure, see [deployment.md](deployment.md).
- For **confirming it runs**, see [verification.md](verification.md).

---

## 1. What this is

Three ML models predict Target / Floor / Start prices for electronics. The models
are stable; the real risk is **data and concept drift**. This platform is the
**MLOps wrapper** around those models: ingest → validate → hand off → validate →
snapshot → detect drift → audit → gate promotion. It does **not** train or run the
pricing model — that is owned by the Data Science team (BYOM, see §5).

---

## 2. System context

```mermaid
flowchart TB
    subgraph Source["Source systems"]
        CSV["masked_input_dataset.csv\n(DWH export, source of truth)"]
    end

    subgraph Platform["Pricing MLOps Platform (Azure, public PaaS)"]
        SQLsrc[("Azure SQL\npricing_source_db")]
        ADLS[["ADLS Gen2\ninput / curated / handoff /\nsnapshot / baselines / data-docs"]]
        ADF{{"Azure Data Factory\npricing_mlops_main"}}
        FUNC["Azure Functions\ndrift_check (Durable)"]
        GX["Great Expectations 1.x\n(runner.py, in-process)"]
        SQLaudit[("Azure SQL\npricing_audit_db")]
        KV["Key Vault"]
        OBS["Log Analytics +\nApp Insights"]
    end

    subgraph DS["Data Science team (BYOM)"]
        MODEL["Pricing model\n(their compute)"]
        DUMMY["Dummy Model\nsrc/dummy_model (stand-in)"]
    end

    CSV -->|src/data_loader| SQLsrc
    SQLsrc -->|ADF Copy| ADLS
    ADF --> GX
    ADLS <-->|read input / write recommendations| MODEL
    ADLS <-->|same file contract| DUMMY
    ADF --> FUNC
    GX --> SQLaudit
    FUNC --> SQLaudit
    ADF --> SQLaudit
    FUNC -.reads secrets.-> KV
    FUNC -.traces/metrics.-> OBS
    ADF -.orchestrates.-> SQLsrc & ADLS & FUNC
```

---

## 3. End-to-end data flow

```mermaid
flowchart LR
    A["masked_input_dataset.csv"] -->|"data_loader\nTRUNCATE+INSERT (idempotent)"| B[("pricing_source_db")]
    B -->|"ADF Copy"| C["ADLS: input/{run_date}/data.parquet"]
    C -->|"GX curated_features suite"| D["ADLS: curated/{run_date}/features.parquet"]
    D -->|"Dummy / Real model\n(file handoff)"| E["ADLS: handoff/{run_id}/recommendations.parquet"]
    E -->|"GX model_inputs suite\n(enforced contract)"| F["ADLS: model-output-snapshot/{run_date}/{run_id}.parquet"]
    F -->|"Azure Function: drift_check"| G[("Audit DB: drift_results\ntraffic-light")]
    G -->|"promotion gate"| H[("model_run_log\nstatus = COMPLETED")]
```

Every arrow is a step in the ADF pipeline, and every step writes to the audit DB.
The `run_id` (UUID) is the universal correlation ID — it appears in storage paths,
log lines, audit rows, and App Insights traces.

### Code that implements each hop

| Hop | Code | Notes |
|---|---|---|
| CSV → source DB | [src/data_loader/loader.py](../src/data_loader/loader.py) | TRUNCATE + batched INSERT; mirrors the 30-column CSV exactly |
| source DB → input parquet | ADF Copy (`ExtractToADLS`) | [pipelines/pricing_mlops_main.json](../pipelines/pricing_mlops_main.json) |
| input → curated (validate) | [src/data_quality/runner.py](../src/data_quality/runner.py) + `curated_features.json` | critical failure stops the run |
| produce recommendations | [src/dummy_model/model.py](../src/dummy_model/model.py) (or real model) | identical file contract |
| validate model output | runner.py + `model_inputs.json` | the enforced schema contract (§6 of CLAUDE.md) |
| snapshot | ADF Copy (`PromoteToSnapshot`) | immutable, content-hashed |
| drift | [src/functions/drift_check](../src/functions/drift_check/function_app.py) | Durable orchestration, fan-out |
| audit / gate | [src/common/audit.py](../src/common/audit.py) | terminal status on `model_run_log` |

---

## 4. Run lifecycle (orchestration + audit)

The ADF pipeline `pricing_mlops_main` drives one run. Each activity has a failure
path that records a terminal status, so no run is ever left dangling.

```mermaid
sequenceDiagram
    autonumber
    participant ADF as ADF pipeline
    participant AUDIT as pricing_audit_db
    participant ADLS as ADLS Gen2
    participant GX as GX runner
    participant MODEL as Model (Dummy/Real)
    participant FUNC as drift_check Function

    ADF->>AUDIT: StartRunLog → model_run_log (STARTED)
    ADF->>ADLS: ExtractToADLS (source DB → input parquet)
    ADF->>GX: ValidateCuratedFeatures (curated_features suite)
    GX->>AUDIT: data_quality_log row
    alt critical failure
        ADF->>AUDIT: OnValidateCuratedFail → FAILED_VALIDATION
    end
    ADF->>ADLS: WaitForModelOutput (Until handoff/{run_id} exists)
    MODEL->>ADLS: write handoff/{run_id}/recommendations.parquet
    ADF->>GX: ValidateModelInputs (model_inputs suite)
    GX->>AUDIT: data_quality_log row
    alt critical failure
        ADF->>AUDIT: OnValidateModelFail → FAILED_VALIDATION
    end
    ADF->>ADLS: PromoteToSnapshot (+ snapshot metadata row)
    ADF->>FUNC: RunDriftCheck (HTTP start)
    FUNC->>ADLS: load baseline + current (column-projected)
    FUNC->>AUDIT: drift_results (traffic light)
    alt RED drift
        ADF->>AUDIT: OnDriftFail → FAILED_DRIFT
    end
    ADF->>AUDIT: FinishRunCompleted → COMPLETED
```

### `model_run_log` status machine

```mermaid
stateDiagram-v2
    [*] --> STARTED
    STARTED --> FAILED_VALIDATION: GX critical failure
    STARTED --> FAILED_DRIFT: traffic light RED
    STARTED --> FAILED_RUNTIME: unhandled error
    STARTED --> CANCELLED: manual / timeout
    STARTED --> COMPLETED: all gates pass
    FAILED_VALIDATION --> [*]
    FAILED_DRIFT --> [*]
    FAILED_RUNTIME --> [*]
    CANCELLED --> [*]
    COMPLETED --> [*]
```

**Invariant:** every run gets a `STARTED` row before any work, and reaches exactly
one terminal status. Every ADLS snapshot has a matching
`model_output_snapshot_metadata` row.

---

## 5. BYOM (Bring Your Own Model)

The Data Science team owns the model end-to-end. The handoff is **only** files in
ADLS:

```mermaid
flowchart LR
    P["Platform"] -->|"writes\ncurated/{run_date}/features.parquet"| L[["ADLS"]]
    L -->|"reads"| M["DS model (their compute)"]
    M -->|"writes\nhandoff/{run_id}/recommendations.parquet"| L
    L -->|"validate + snapshot + monitor"| P
```

The Dummy Model (`src/dummy_model/`) implements the exact same file contract,
returning the fixed `masked_output_recommendations.csv` as Parquet. Swapping to the
real model is a **configuration change** (`USE_DUMMY_MODEL=false`) as long as the
real output passes the `model_inputs` suite.

---

## 6. Audit spine

Four tables in `pricing_audit_db` are the backbone of reproducibility and audit:

| Table | Shape | Purpose |
|---|---|---|
| `model_run_log` | temporal table, 1 row/run | master ledger + 4-way reproducibility key (`code_commit_sha`, `dataset_version`, `model_version`, `baseline_id`) |
| `model_output_snapshot_metadata` | append-only (trigger) | content-hashed pointers to immutable snapshot Parquet |
| `data_quality_log` | append-only (trigger) | one row per GX suite run; failed expectations as JSON |
| `drift_results` | append-only | per-feature metrics, per-segment scores, traffic-light state |

An auditor can reconstruct "why was this run RED?" from `drift_results` alone.

---

## 7. Drift detection

Three complementary methods, chosen by signal type:

| Method | Features | Why |
|---|---|---|
| **PSI** | `rslpriceusd`, `quantity`, cost columns | distribution shift on right-skewed price/qty data (log-scale bins) |
| **KS** (`ks_2samp`) | `elasticity_mean`, `elasticity_sd` | mode shifts in symmetric features |
| **Two-proportion z-test** | `P20_Was_Adjusted` | margin-compression early warning (baseline ~0.31%) |

```mermaid
flowchart TD
    subgraph perfeature["Per-feature signal"]
        PSI["PSI vs frozen baseline bins"] --> FL["feature light"]
        KS["KS p-value"] --> FL
        Z["proportion |z|"] --> FL
    end
    FL --> SEG["worst light per distysegment"]
    SEG --> AGG["revenue-weighted MAX across segments"]
    AGG --> DEC{"final light"}
    DEC -->|GREEN| OK["promote"]
    DEC -->|YELLOW| WARN["promote + warn"]
    DEC -->|RED| STOP["FAILED_DRIFT"]
```

Key rules (see [CLAUDE.md §5](../CLAUDE.md)):

- **PSI bin edges are frozen in the baseline** — never recomputed at runtime.
  Out-of-range values are clipped into the outer bins.
- **Log-scale bins** for prices/quantities/costs (data spans 5+ orders of magnitude).
- The final light is a **revenue-weighted max** across `distysegment × vpareadescription`
  — a RED in any revenue-bearing segment surfaces, never diluted by averaging.
- Baselines are **immutable** once assigned a `baseline_id`.

---

## 8. Service inventory

| Concern | Azure Service | Notes |
|---|---|---|
| Source DWH simulation | Azure SQL Database | Serverless, auto-pause |
| Audit & metadata | Azure SQL Database | Serverless, separate logical server |
| Raw/curated/snapshots/baselines | ADLS Gen2 | lifecycle tiering |
| Secrets | Key Vault (Standard) | |
| Drift compute | Azure Functions | Flex Consumption |
| Orchestration | Azure Data Factory | **no** Managed VNet |
| Quality gates | Great Expectations 1.x | self-hosted, in-process |
| Observability | Log Analytics + App Insights | |
| CI/CD | GitHub Actions | |

---

## 9. Security posture (current phase)

- **Public PaaS endpoints** with compensating controls — no private endpoints / VNet integration in this phase.
- **Managed Identities** for all service-to-service auth; no connection strings, SAS, or SP secrets in code.
- **AAD-only authentication** on both SQL databases; TLS 1.2 minimum.
- **Firewall rules** on SQL and Storage scoped to named IP ranges / service tags.
- **RBAC at the data plane**, scoped to the minimum containers/schemas/roles.
- **Append-only audit tables** enforced by DDL triggers; nothing is ever deleted.
- **Diagnostic settings** on every resource route to Log Analytics.
