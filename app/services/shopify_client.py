"""Shopify Storefront GraphQL client with deterministic dual-mode mock fallback."""

import re
from typing import Any
import httpx
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import CartState
from app.services.vector_catalog import catalog_store

logger = get_logger("shopify_client")

CREATE_CART_MUTATION = """
mutation cartCreate($input: CartInput!) {
  cartCreate(input: $input) {
    cart {
      id
      checkoutUrl
      totalQuantity
      cost {
        totalAmount {
          amount
          currencyCode
        }
      }
      lines(first: 10) {
        edges {
          node {
            id
            quantity
            merchandise {
              ... on ProductVariant {
                id
                title
                sku
                price {
                  amount
                  currencyCode
                }
              }
            }
          }
        }
      }
    }
    userErrors {
      field
      message
    }
  }
}
"""

GET_PRODUCT_BY_HANDLE_QUERY = """
query getProductByHandle($handle: String!) {
  product(handle: $handle) {
    id
    title
    handle
    description
    availableForSale
    variants(first: 10) {
      edges {
        node {
          id
          title
          sku
          availableForSale
          quantityAvailable
          price {
            amount
            currencyCode
          }
        }
      }
    }
  }
}
"""


class ShopifyStorefrontClient:
    """Async client interacting with Shopify Storefront GraphQL API or deterministic engine."""

    def __init__(self, use_mock: bool | None = None):
        self.use_mock = use_mock if use_mock is not None else settings.USE_MOCK_SERVICES
        self.domain = settings.SHOPIFY_STORE_DOMAIN
        self.endpoint = f"https://{self.domain}/api/2024-07/graphql.json"
        self.access_token = settings.SHOPIFY_STOREFRONT_ACCESS_TOKEN

    def verify_stock(self, sku: str, requested_qty: int = 1) -> tuple[bool, int]:
        """Verify real-time inventory quantity for a variant SKU.

        Returns: (is_available, current_stock_count)
        """
        prod = catalog_store.get_product_by_id_or_sku(sku)
        if not prod:
            return False, 0

        clean_sku = sku.strip().upper()
        for variant in prod.variants:
            if variant.sku.upper() == clean_sku:
                is_available = variant.inventory_quantity >= requested_qty
                return is_available, variant.inventory_quantity

        # If SKU was product-level, check primary variant
        primary = prod.get_primary_variant()
        if primary:
            return primary.inventory_quantity >= requested_qty, primary.inventory_quantity
        return False, 0

    def generate_checkout_url(self, cart: CartState, channel: str = "web") -> str:
        """Construct a deterministic pre-filled Shopify checkout permalink."""
        if not cart.items:
            return f"https://{self.domain}/cart?channel={channel}"

        # Build permalink format: /cart/{variant_id}:{qty},{variant_id}:{qty}
        parts: list[str] = []
        for item in cart.items:
            # Extract numeric suffix if variant has prefix (e.g. var_101 -> 101)
            numeric_id = re.sub(r"[^\d]", "", item.variant_id) or item.variant_id
            parts.append(f"{numeric_id}:{item.quantity}")

        path = ",".join(parts)
        url = f"https://{self.domain}/cart/{path}?channel={channel}"

        if cart.applied_discount_code:
            url += f"&discount={cart.applied_discount_code}"

        return url

    async def execute_graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute GraphQL query against live Shopify Storefront API when in production mode."""
        if self.use_mock or not self.access_token or "mock" in self.access_token:
            logger.info("Executing Shopify query via deterministic mock engine")
            return {"data": {}, "errors": None}

        headers = {
            "Content-Type": "application/json",
            "X-Shopify-Storefront-Access-Token": self.access_token,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                self.endpoint,
                headers=headers,
                json={"query": query, "variables": variables or {}},
            )
            response.raise_for_status()
            return response.json()


# Global Shopify client singleton
shopify_client = ShopifyStorefrontClient()
