# Deployment — First Run on Azure

A first-glance, end-to-end walkthrough for standing the platform up in a fresh
Azure environment (`dev` shown; `staging`/`prod` differ only by parameter values).

After deploying, run the smoke tests in [verification.md](verification.md).

> Conventions: resource names come from [infra/modules/naming.bicep](../infra/modules/naming.bicep)
> (`{type}-{workload}-{component}-{env}-{region}-{instance}`). For `dev`/`eastus2`
> that yields e.g. `sql-pricing-source-dev-eastus2-001`, storage `stpricingdev001`,
> Function `func-pricing-drift-dev-eastus2-001`, Key Vault `kv-pricing-dev-eastus2-001`.

---

## Order of operations

```mermaid
flowchart TD
    A["0. Prerequisites"] --> B["1. Fill bicepparam (AAD, IPs)"]
    B --> C["2. Create resource group"]
    C --> D["3. what-if + deploy main.bicep"]
    D --> E["4. Capture stack outputs"]
    E --> F["5. Grant data-plane RBAC\n(Storage + SQL AAD users)"]
    F --> G["6. Apply SQL migrations\n(source + audit)"]
    G --> H["7. Create ADLS containers"]
    H --> I["8. Load source data"]
    I --> J["9. Generate + publish a baseline"]
    J --> K["10. Deploy the Function app"]
    K --> L["11. Import the ADF pipeline + linked services"]
    L --> M["12. Trigger a run"]
    M --> N["→ verification.md"]
```

---

## 0. Prerequisites

- **Azure CLI** with the Bicep extension: `az bicep install`
- **Azure Functions Core Tools v4**: `func --version`
- **sqlcmd** (`go-sqlcmd` or ODBC version) with AAD support
- **Microsoft ODBC Driver 18 for SQL Server** (`msodbcsql18`) on the loader machine
- Local Python env per the [README](../README.md) (`pip install -e ".[dev,functions]"`)
- An **AAD group** that will be the SQL administrator (capture its **object ID** and **display name**)
- Permission to create resources + assign RBAC in the target subscription (`Owner` or `Contributor` + `User Access Administrator`)

```bash
az login
az account set --subscription "<subscription-id>"
```

---

## 1. Fill in the environment parameters

Edit [infra/envs/dev.bicepparam](../infra/envs/dev.bicepparam):

```bicep
param aadTenantId      = '<your-tenant-id>'
param aadAdminObjectId = '<your-aad-group-object-id>'
param aadAdminLogin    = '<your-aad-group-display-name>'
param allowedIpRanges  = ['<your.ip.add.ress>']   // dev machine / CI egress
```

---

## 2. Resource group

```bash
az group create -n rg-pricing-mlops-dev -l eastus2
```

## 3. Preview and deploy the infrastructure

```bash
# Preview
az deployment group what-if \
  --resource-group rg-pricing-mlops-dev \
  --template-file infra/main.bicep \
  --parameters infra/envs/dev.bicepparam

# Deploy
az deployment group create \
  --resource-group rg-pricing-mlops-dev \
  --template-file infra/main.bicep \
  --parameters infra/envs/dev.bicepparam
```

This provisions: Log Analytics + App Insights, ADLS Gen2 storage, Key Vault, two
SQL servers + databases (source, audit), and the Function App (Flex Consumption)
with a system-assigned Managed Identity. Diagnostic settings route to Log
Analytics. `publicNetworkAccess` is explicit; no VNet integration.

## 4. Capture outputs

```bash
az deployment group show -g rg-pricing-mlops-dev -n main \
  --query properties.outputs -o json
```

You'll use `adlsAccountName`, `sourceDbServer`, `auditDbServer`,
`functionAppHostname`, and `keyVaultUri` below.

---

## 5. Grant data-plane RBAC and SQL access

Control-plane deployment does **not** grant data-plane access. Add it explicitly
(least privilege).

**Storage** — let the Function MI (and your identity, for loading) read/write blobs:

```bash
FUNC_MI=$(az functionapp identity show -g rg-pricing-mlops-dev \
  -n func-pricing-drift-dev-eastus2-001 --query principalId -o tsv)
STG=$(az storage account show -g rg-pricing-mlops-dev -n stpricingdev001 --query id -o tsv)

az role assignment create --assignee "$FUNC_MI" \
  --role "Storage Blob Data Contributor" --scope "$STG"
# Your own identity, for the loader / container creation:
az role assignment create --assignee "<your-user-object-id>" \
  --role "Storage Blob Data Contributor" --scope "$STG"
```

**SQL** — the AAD admin group (from step 1) is already the server admin. Create
contained DB users for the Function MI and any loader identity, in **both** DBs:

```sql
-- Run as the AAD admin against pricing_source_db and pricing_audit_db
CREATE USER [func-pricing-drift-dev-eastus2-001] FROM EXTERNAL PROVIDER;
ALTER ROLE db_datareader  ADD MEMBER [func-pricing-drift-dev-eastus2-001];
ALTER ROLE db_datawriter  ADD MEMBER [func-pricing-drift-dev-eastus2-001];
-- The audit DB also needs EXECUTE on the stored procs the ADF pipeline calls.
```

---

## 6. Apply SQL migrations

Migrations are idempotent (tracked in `_migration_log`, guarded by `IF EXISTS … RETURN`).
Apply each DB's migrations in order, authenticating with AAD (`-G`):

```bash
SRC=sql-pricing-source-dev-eastus2-001.database.windows.net
AUD=sql-pricing-audit-dev-eastus2-001.database.windows.net

sqlcmd -S "$SRC" -d pricing_source_db -G -i sql/source_db/migrations/001_initial.sql
sqlcmd -S "$AUD" -d pricing_audit_db  -G -i sql/audit_db/migrations/001_initial.sql
```

`pricing_source_db` gets `pricing_transactions` (the 30-column DWH mirror).
`pricing_audit_db` gets the four audit tables, the temporal history on
`model_run_log`, and the append-only triggers.

## 7. Create ADLS containers

The container names are defined in [src/common/config.py](../src/common/config.py):

```bash
for c in input curated handoff model-output-snapshot baselines data-docs; do
  az storage container create --account-name stpricingdev001 \
    --name "$c" --auth-mode login
done
```

## 8. Load the source data

The loader is a library function (idempotent TRUNCATE + INSERT). With `az login`
active and the ODBC driver installed:

```bash
python -c "from src.data_loader.loader import load_csv_to_db; \
print(load_csv_to_db('data/reference/masked_input_dataset.csv', \
'sql-pricing-source-dev-eastus2-001.database.windows.net', 'pricing_source_db'))"
```

## 9. Generate and publish a baseline

Drift comparisons need a frozen baseline (immutable once it has a `baseline_id`):

```bash
python - <<'PY'
import pandas as pd
from pathlib import Path
from src.drift_engine.baseline import generate_baseline, save_baseline
df = pd.read_csv("data/reference/masked_input_dataset.csv")
b = generate_baseline(df, schema_version="v1")
print("baseline_id:", b["baseline_id"])
save_baseline(b, Path("data/baselines"))   # then upload to the 'baselines' container
PY
```

Upload the resulting `data/baselines/{baseline_id}/baseline.json` to the
`baselines` container, and make it available to the Function via its
`BASELINES_DIR` (see the Function's app settings).

## 10. Deploy the Function app

```bash
cd src/functions
func azure functionapp publish func-pricing-drift-dev-eastus2-001 --python
```

App settings (ADLS account, audit DB server, Key Vault URI, environment, App
Insights connection) are set by Bicep. Confirm:

```bash
az functionapp config appsettings list \
  -g rg-pricing-mlops-dev -n func-pricing-drift-dev-eastus2-001 -o table
```

## 11. Import the ADF pipeline

The pipeline definition is [pipelines/pricing_mlops_main.json](../pipelines/pricing_mlops_main.json).
Its **linked services and datasets are environment-specific and not committed** —
create them in the target Data Factory (`adf-pricing-dev-eastus2-001`) pointing at:

- the source SQL DB (AAD / MI auth),
- the ADLS account,
- the audit SQL DB (for the `StartRunLog` / `FinishRunCompleted` / `On*Fail` stored procs),
- the Function (for the `Validate*` and `RunDriftCheck` Web Activities).

Then import the pipeline JSON (`az datafactory pipeline create` or Studio → Import).
Grant the ADF Managed Identity the same Storage + SQL roles as in step 5.

## 12. Trigger a run

Run the pipeline (Studio "Debug", a trigger, or `az datafactory pipeline
create-run`). The Dummy Model path (`USE_DUMMY_MODEL=true`) needs no external model.

Then go to [verification.md](verification.md) to confirm the run reached
`COMPLETED` and the audit/drift rows look right.

---

## Switching from Dummy to the real model

Set `USE_DUMMY_MODEL=false` and have the DS team write
`handoff/{run_id}/recommendations.parquet`. As long as that output passes the
`model_inputs` suite, nothing else changes — that is the whole point of the
file-based contract.
