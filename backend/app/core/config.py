"""Settings read from environment variables (or backend/.env when developing)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/quickserve"
    jwt_secret: str = "dev-only-secret-change-me-in-production-0123456789"
    jwt_hours: int = 8
    cors_origins: str = "http://localhost:5173"
    public_app_url: str = "http://localhost:5173"
    public_api_url: str = "http://localhost:8000"
    storage_backend: str = "local"          # local | supabase
    supabase_url: str = ""
    supabase_service_key: str = ""
    payment_gateway: str = "sandbox"        # sandbox (built-in test page) | billplz | stripe
    gateway_webhook_secret: str = "dev-only-webhook-secret"
    # Billplz (payment_gateway=billplz). Keys come from the Billplz *sandbox* account → Settings → Keys & Integration.
    billplz_base_url: str = "https://www.billplz-sandbox.com/api"   # production: https://www.billplz.com/api
    billplz_api_key: str = ""               # API Secret Key (HTTP Basic username)
    billplz_x_signature_key: str = ""       # X Signature Key (verifies callbacks and redirects)
    billplz_collection_id: str = ""         # the collection the bills are created in
    billplz_payer_email: str = "customer@quickserve.test"   # Billplz needs an email or mobile on every bill
    # Stripe (payment_gateway=stripe). Dashboard → Developers → API keys (sk_test_… = test mode) and → Webhooks.
    stripe_base_url: str = "https://api.stripe.com"
    stripe_secret_key: str = ""             # sk_test_… / sk_live_…
    stripe_webhook_secret: str = ""         # whsec_… of the webhook endpoint (verifies Stripe-Signature)

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_config() -> Config:
    return Config()
