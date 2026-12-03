"""Base settings shared by all services (env vars; Key Vault CSI mounts appear as env via Helm in Azure)."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "service"
    APP_ENV: str = "local"
    TENANT_ID: str = "default"
    LOG_LEVEL: str = "INFO"
    PORT: int = 8000

    DATABASE_URL: str = ""
    AUTO_CREATE_SCHEMA: bool = True
    REDIS_URL: str = "redis://localhost:6379/0"

    EVENT_BUS_DRIVER: str = "redis"  # redis | servicebus
    SERVICEBUS_CONNECTION: str = ""
    SERVICEBUS_FQDN: str = ""
    KAFKA_BOOTSTRAP: str = ""
    KAFKA_SASL_CONNECTION_STRING: str = ""  # Azure Event Hubs Kafka endpoint

    # Observability
    METRICS_ENABLED: bool = True
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""
    APPLICATIONINSIGHTS_CONNECTION_STRING: str = ""

    JWT_ISSUER: str = "insurasafe-identity"
    JWT_AUDIENCE: str = "insurasafe-api"
    JWKS_URL: str = "http://localhost:8001/.well-known/jwks.json"
    ENFORCE_STAFF_MFA: bool = False

    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # Azure Blob / Azurite
    BLOB_CONNECTION_STRING: str = ""
    STORAGE_ACCOUNT_URL: str = ""
    BLOB_PUBLIC_ENDPOINT: str = ""  # rewrite for SAS URLs handed to browsers (Azurite via localhost)
    SAS_TTL_SECONDS: int = 300

    # Service URLs (overridden in compose / Helm)
    IDENTITY_URL: str = "http://localhost:8001"
    CUSTOMER_URL: str = "http://localhost:8002"
    POLICY_URL: str = "http://localhost:8003"
    QUOTE_URL: str = "http://localhost:8004"
    PREMIUM_URL: str = "http://localhost:8005"
    PAYMENT_URL: str = "http://localhost:8006"
    CLAIMS_URL: str = "http://localhost:8007"
    NOTIFICATION_URL: str = "http://localhost:8008"
    DOCUMENT_URL: str = "http://localhost:8009"
    RAG_URL: str = "http://localhost:8010"
    ADMIN_URL: str = "http://localhost:8011"
    AUDIT_URL: str = "http://localhost:8012"
    ANALYTICS_URL: str = "http://localhost:8013"
    ASSISTANT_URL: str = "http://localhost:8014"

    CURRENCY: str = "INR"  # TBD by tenant (domain-context Open Q2)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
