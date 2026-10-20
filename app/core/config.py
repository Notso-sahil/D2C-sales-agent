"""Application configuration powered by Pydantic v2 Settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for Omni-Channel D2C AI Sales Agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Omni-Channel Autonomous D2C AI Sales Agent"
    ENVIRONMENT: str = "development"
    USE_MOCK_SERVICES: bool = True

    # Infrastructure endpoints
    REDIS_URL: str = "redis://localhost:6379/0"
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/d2c_agent"

    # Shopify Storefront & Webhook credentials
    SHOPIFY_STORE_DOMAIN: str = "mock-d2c-store.myshopify.com"
    SHOPIFY_STOREFRONT_ACCESS_TOKEN: str = "mock-storefront-token"
    SHOPIFY_WEBHOOK_SECRET: str = "shopify-secret-key-123"

    # Meta Cloud API (WhatsApp & Instagram DM) credentials
    META_VERIFY_TOKEN: str = "meta-verify-token-123"
    META_APP_SECRET: str = "meta-app-secret-123"
    META_ACCESS_TOKEN: str = "meta-access-token-123"
    META_PHONE_NUMBER_ID: str = "100000000000001"

    # LLM Reasoning & Brand Safety
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gemini-2.5-flash"
    CONFIDENCE_THRESHOLD: float = 0.75

    # Guardrails: Margin Floors and Discount Caps
    MIN_GROSS_MARGIN_FLOOR: float = 0.45  # 45% minimum gross margin floor
    MAX_DISCOUNT_CAP: float = 0.25  # 25% absolute maximum discount cap


# Global settings singleton
settings = Settings()
