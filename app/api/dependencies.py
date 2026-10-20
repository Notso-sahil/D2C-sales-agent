"""FastAPI dependency injection providers."""

from app.core.config import Settings, settings
from app.services.cart_recovery import AbandonedCartRecoveryService, recovery_service
from app.services.discount_engine import DiscountEngine, discount_engine
from app.services.guardrails import BrandSafetyGuardrail, guardrail_engine
from app.services.meta_messaging import OmniChannelDispatcher, dispatcher
from app.services.redis_store import OmniChannelStateStore, state_store
from app.services.shopify_client import ShopifyStorefrontClient, shopify_client
from app.services.vector_catalog import VectorCatalogStore, catalog_store


def get_settings() -> Settings:
    """Provide application configuration settings."""
    return settings


def get_catalog() -> VectorCatalogStore:
    """Provide product vector catalog store."""
    return catalog_store


def get_state_store() -> OmniChannelStateStore:
    """Provide cross-channel customer session state store."""
    return state_store


def get_discount_engine() -> DiscountEngine:
    """Provide margin-safe discount engine."""
    return discount_engine


def get_guardrail() -> BrandSafetyGuardrail:
    """Provide brand safety guardrails."""
    return guardrail_engine


def get_dispatcher() -> OmniChannelDispatcher:
    """Provide omni-channel outbound messaging dispatcher."""
    return dispatcher


def get_shopify() -> ShopifyStorefrontClient:
    """Provide Shopify client."""
    return shopify_client


def get_recovery_service() -> AbandonedCartRecoveryService:
    """Provide abandoned cart recovery service."""
    return recovery_service
