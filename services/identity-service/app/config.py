from insurasafe_common.settings import ServiceSettings


class Settings(ServiceSettings):
    APP_NAME: str = "identity-service"
    PORT: int = 8001
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/identity_db"
    ACCESS_TOKEN_TTL_MIN: int = 15
    REFRESH_TOKEN_TTL_DAYS: int = 7
    LOCKOUT_THRESHOLD: int = 5
    LOCKOUT_MINUTES: int = 15
    PASSWORD_MIN_LENGTH: int = 12
    AUTO_VERIFY_EMAIL: bool = True  # local convenience; prod = false (verification e-mail)
    PUBLIC_APP_URL: str = "http://localhost:3000"
    REFRESH_COOKIE_SECURE: bool = False  # true behind HTTPS
    SEED_DEMO_USERS: bool = True
    SEED_PASSWORD: str = "InsuraSafe@2026"
    # Microsoft Entra ID / External ID federation (frontend signs in with MSAL, then exchanges the ID token)
    PUBLIC_BASE_URL: str = ""  # e.g. https://api.insurasafe.example — makes jwks_uri absolute for APIM validate-jwt
    ENTRA_ENABLED: bool = False
    ENTRA_TENANT_ID: str = ""
    ENTRA_CLIENT_ID: str = ""  # audience of the ID token = SPA app registration client id
    ENTRA_ISSUER: str = ""  # default https://login.microsoftonline.com/<tenant>/v2.0 (External ID: https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0)
    ENTRA_JWKS_URL: str = ""  # default https://login.microsoftonline.com/<tenant>/discovery/v2.0/keys
    ENTRA_ROLE_MAP: str = '{"InsuraSafe.Admin": "ADMIN", "InsuraSafe.Underwriter": "UNDERWRITER", "InsuraSafe.ClaimsAdjuster": "CLAIMS_ADJUSTER", "InsuraSafe.ClaimsManager": "CLAIMS_MANAGER", "InsuraSafe.Actuary": "ACTUARY", "InsuraSafe.PricingAnalyst": "PRICING_ANALYST", "InsuraSafe.Finance": "FINANCE", "InsuraSafe.Analyst": "ANALYST", "InsuraSafe.Auditor": "AUDITOR", "InsuraSafe.Support": "SUPPORT"}'

    @property
    def entra_issuer(self) -> str:
        return self.ENTRA_ISSUER or f"https://login.microsoftonline.com/{self.ENTRA_TENANT_ID}/v2.0"

    @property
    def entra_jwks(self) -> str:
        return self.ENTRA_JWKS_URL or f"https://login.microsoftonline.com/{self.ENTRA_TENANT_ID}/discovery/v2.0/keys"


settings = Settings()
