# Pricing Intelligence MLOps Platform

MLOps wrapper around three pricing ML models (Target, Floor, Start prices for electronics). Handles ingest, validation, orchestration, drift detection, audit, and promotion gating. The models themselves are owned and run by the Data Science team — our contract with them is **file-based only** (ADLS Gen2).

## Documentation

| Doc | What it covers |
|---|---|
| [docs/architecture.md](docs/architecture.md) | How the whole system works, with diagrams |
| [docs/deployment.md](docs/deployment.md) | First-time deployment to Azure, step by step |
| [docs/verification.md](docs/verification.md) | How to confirm everything is running correctly |
| [CLAUDE.md](CLAUDE.md) | Engineering standards, data realities, conventions |
| [docs/adr/](docs/adr/) | Architecture Decision Records |

## Local Setup

The project targets **Python 3.11** (Azure Functions runtime constraint). It is developed with **pyenv** + a project-local virtualenv. `pyodbc` needs the native **unixODBC** library installed at the OS level.

### 1. System prerequisite — unixODBC

```bash
# macOS
brew install unixodbc

# Debian/Ubuntu
sudo apt-get update && sudo apt-get install -y unixodbc unixodbc-dev
```

To actually connect to Azure SQL (not needed for unit tests, which mock the
connection) you also need the **Microsoft ODBC Driver 18 for SQL Server**
(`msodbcsql18`) — see Microsoft's install docs for your OS.

### 2. Python environment (pyenv)

```bash
# Install the interpreter (once) and a project-local virtualenv
pyenv install 3.11.15
pyenv virtualenv 3.11.15 pricing-mlops
pyenv local pricing-mlops          # writes .python-version (gitignored)

# Install the package with dev extras
pip install -e ".[dev]"            # add ,functions for the Azure Functions deps
```

> Prefer `uv`? `pip install uv && uv pip install -e ".[dev]"` works too. CI and
> the devcontainer use `uv`; both produce the same environment.

### 3. Reference data

Place the two anonymized CSVs in `data/reference/` (they are gitignored and
supplied out-of-band — they are the **source of truth** for the schemas):

- `masked_input_dataset.csv` (~234k rows × 30 columns)
- `masked_output_recommendations.csv` (~8,314 rows × 40 columns)

### 4. Run the checks

```bash
ruff format --check src/ tests/     # formatting
ruff check src/ tests/              # lint
mypy src/ --strict                  # types
pytest tests/unit/                  # unit tests + 80% coverage gate

# Integration checks that validate the GX suites against the real CSVs
# (skipped by default; need the reference CSVs present):
INTEGRATION_TESTS=1 pytest tests/integration/
```

Pre-commit hooks enforce the same gates:

```bash
pre-commit install
```

## Key Concepts

- **BYOM** — model execution is owned by the DS team; the handoff is files in ADLS Gen2 only.
- **Dummy Model** (`src/dummy_model/`) mirrors the real model's file interface so the whole pipeline can run end-to-end today.
- **Audit Spine** — every run writes to four tables in `pricing_audit_db`; nothing is ever deleted.
- **Drift Engine** — PSI for price/quantity features, KS for symmetric features, proportion z-test for margin compression; revenue-weighted traffic light.
- **`run_id`** — UUID that flows through storage paths, log lines, audit rows, and App Insights traces.

## Environment Variables

Copy [.env.example](.env.example) to `.env` (gitignored) and fill in your values.
Authentication is via `DefaultAzureCredential` — run `az login` locally or use a
Managed Identity in Azure. No secrets belong in `.env`.

## Deploying to Azure

See [docs/deployment.md](docs/deployment.md) for the full walkthrough. In short:

```bash
az group create -n rg-pricing-mlops-dev -l eastus2
az deployment group create \
  --resource-group rg-pricing-mlops-dev \
  --template-file infra/main.bicep \
  --parameters infra/envs/dev.bicepparam
```

Then apply SQL migrations, load source data, deploy the Function app and the ADF
pipeline, and run the smoke tests in [docs/verification.md](docs/verification.md).
