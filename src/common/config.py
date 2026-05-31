from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient


@dataclass(frozen=True)
class AppConfig:
    # Azure environment
    environment: str
    azure_subscription_id: str
    azure_resource_group: str

    # Storage
    adls_account_name: str
    adls_container_input: str = "input"
    adls_container_curated: str = "curated"
    adls_container_handoff: str = "handoff"
    adls_container_snapshot: str = "model-output-snapshot"
    adls_container_baselines: str = "baselines"
    adls_container_datadocs: str = "data-docs"

    # SQL — server FQDNs, no passwords (AAD auth)
    source_db_server: str = ""
    source_db_name: str = "pricing_source_db"
    audit_db_server: str = ""
    audit_db_name: str = "pricing_audit_db"

    # Key Vault
    key_vault_url: str = ""

    # App Insights
    appinsights_connection_string: str = ""

    # Dummy model output path (relative to handoff container root)
    dummy_model_output_filename: str = "recommendations.parquet"

    # Feature flags
    use_dummy_model: bool = True


def _require_env(key: str) -> str:
    value = os.environ.get(key)
    if not value:
        raise RuntimeError(f"Required environment variable '{key}' is not set")
    return value


def _get_secret(client: SecretClient, name: str) -> str:
    """Retrieve a secret from Key Vault; fall back to env var with the same name uppercased."""
    env_fallback = os.environ.get(name.upper().replace("-", "_"))
    if env_fallback:
        return env_fallback
    secret = client.get_secret(name)
    return secret.value or ""


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    """Load config from environment + Key Vault. Result is cached for the process lifetime."""
    environment = os.environ.get("ENVIRONMENT", "dev")
    kv_url = os.environ.get("KEY_VAULT_URL", "")

    # Connection strings for SQL come from Key Vault in prod; env vars in dev/test
    source_db_server = os.environ.get("SOURCE_DB_SERVER", "")
    audit_db_server = os.environ.get("AUDIT_DB_SERVER", "")
    appinsights_conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "")

    if kv_url and environment != "local":
        credential = DefaultAzureCredential()
        kv_client = SecretClient(vault_url=kv_url, credential=credential)
        source_db_server = source_db_server or _get_secret(kv_client, "source-db-server")
        audit_db_server = audit_db_server or _get_secret(kv_client, "audit-db-server")
        appinsights_conn = appinsights_conn or _get_secret(
            kv_client, "appinsights-connection-string"
        )

    return AppConfig(
        environment=environment,
        azure_subscription_id=os.environ.get("AZURE_SUBSCRIPTION_ID", ""),
        azure_resource_group=os.environ.get("AZURE_RESOURCE_GROUP", ""),
        adls_account_name=_require_env("ADLS_ACCOUNT_NAME"),
        source_db_server=source_db_server,
        audit_db_server=audit_db_server,
        key_vault_url=kv_url,
        appinsights_connection_string=appinsights_conn,
        use_dummy_model=os.environ.get("USE_DUMMY_MODEL", "true").lower() == "true",
    )
