"""Settings from environment variables. Names are documented in .env.example; values never live in git."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _normalise_url(url: str) -> str:
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    auth_mode: str  # "oidc" (Aadi Identity) or "dev" (local development only)
    app_base_url: str
    session_secret: str
    identity_issuer_url: str
    identity_client_id: str
    identity_client_secret: str
    identity_product_key: str = "employees"
    identity_product_secret: str = ""  # lets this product enrol its people in Aadi Identity
    identity_service_client_id: str = ""  # preferred way to call Identity: a service client for audience "identity"
    identity_service_client_secret: str = ""
    email_service_url: str = ""  # Aadi shared Email service (audience "email"); blank = no email, in-app notices only
    document_service_url: str = ""  # Aadi shared Document service (audience "document"); blank = payslips generated on demand, not stored
    identity_issuer_also_accept: tuple[str, ...] = ()  # extra issuer addresses trusted during an issuer move (ADR-014)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


def load_settings(env=None) -> Settings:
    e = os.environ if env is None else env
    s = Settings(
        app_env=e.get("APP_ENV", "development"),
        database_url=_normalise_url(e.get("DATABASE_URL", "")),
        auth_mode=e.get("AUTH_MODE", "oidc"),
        app_base_url=e.get("APP_BASE_URL", "http://localhost:5175").rstrip("/"),
        session_secret=e.get("SESSION_SECRET", ""),
        identity_issuer_url=e.get("IDENTITY_ISSUER_URL", "").rstrip("/"),
        identity_issuer_also_accept=tuple(i.strip().rstrip("/") for i in e.get("IDENTITY_ISSUER_ALSO_ACCEPT", "").split(",") if i.strip()),
        identity_client_id=e.get("IDENTITY_CLIENT_ID", ""),
        identity_client_secret=e.get("IDENTITY_CLIENT_SECRET", ""),
        identity_product_key=e.get("IDENTITY_PRODUCT_KEY", "employees"),
        identity_product_secret=e.get("IDENTITY_PRODUCT_SECRET", "").strip(),
        identity_service_client_id=e.get("IDENTITY_SERVICE_CLIENT_ID", "").strip(),
        identity_service_client_secret=e.get("IDENTITY_SERVICE_CLIENT_SECRET", "").strip(),
        email_service_url=e.get("EMAIL_SERVICE_URL", "").strip().rstrip("/"),
        document_service_url=e.get("DOCUMENT_SERVICE_URL", "").strip().rstrip("/"),
    )
    if s.is_production and s.auth_mode == "dev":
        raise RuntimeError("AUTH_MODE=dev is not allowed when APP_ENV=production.")
    if s.is_production and not (s.session_secret and s.identity_issuer_url and s.identity_client_id):
        raise RuntimeError("Production needs SESSION_SECRET, IDENTITY_ISSUER_URL and IDENTITY_CLIENT_ID.")
    return s
