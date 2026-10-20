"""Tests for FastAPI HTTP endpoints, Meta & Shopify webhook HMACs, and cart recovery."""

import hashlib
import hmac
import json
import pytest
from httpx import AsyncClient
from app.core.config import settings
from app.models.domain import CartItem, CartState
from app.services.redis_store import state_store
from app.services.vector_catalog import catalog_store


@pytest.mark.asyncio
async def test_health_endpoint(async_client: AsyncClient):
    """Verify /health returns healthy status and benchmark readiness."""
    response = await async_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["benchmark_ready"] is True


@pytest.mark.asyncio
async def test_chat_message_endpoint(async_client: AsyncClient):
    """Verify POST /api/v1/chat/message returns structured AgentResponse."""
    payload = {
        "customer_id": "api_user_1",
        "channel": "whatsapp",
        "message_text": "Show me electrolyte serums for hydration",
    }
    response = await async_client.post("/api/v1/chat/message", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "Helio Hydro-Glow" in data["reply_text"]
    assert data["latency_ms"] >= 0.0
    assert data["cart"]["customer_id"] == "api_user_1"


@pytest.mark.asyncio
async def test_meta_webhook_challenge(async_client: AsyncClient):
    """Verify Meta handshake verification."""
    # Correct verify token
    params_ok = {
        "hub.mode": "subscribe",
        "hub.verify_token": settings.META_VERIFY_TOKEN,
        "hub.challenge": "1234567890_challenge",
    }
    resp_ok = await async_client.get("/api/v1/webhooks/meta", params=params_ok)
    assert resp_ok.status_code == 200
    assert resp_ok.text == "1234567890_challenge"

    # Bad verify token
    params_bad = {
        "hub.mode": "subscribe",
        "hub.verify_token": "wrong_token",
        "hub.challenge": "bad_challenge",
    }
    resp_bad = await async_client.get("/api/v1/webhooks/meta", params=params_bad)
    assert resp_bad.status_code == 403


@pytest.mark.asyncio
async def test_meta_webhook_inbound_and_signature(async_client: AsyncClient):
    """Verify Meta HMAC-SHA256 signature enforcement and inbound processing."""
    body_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "meta_customer_99",
                                    "text": {"body": "Tell me about your hydration serums"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    body_bytes = json.dumps(body_payload).encode("utf-8")

    # Generate valid signature
    valid_sig = "sha256=" + hmac.new(
        key=settings.META_APP_SECRET.encode("utf-8"),
        msg=body_bytes,
        digestmod=hashlib.sha256,
    ).hexdigest()

    # Request with valid signature
    resp = await async_client.post(
        "/api/v1/webhooks/meta",
        content=body_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": valid_sig},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "processed"

    # Request with invalid signature
    resp_bad = await async_client.post(
        "/api/v1/webhooks/meta",
        content=body_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=invalidhash123"},
    )
    assert resp_bad.status_code == 403


@pytest.mark.asyncio
async def test_shopify_inventory_webhook(async_client: AsyncClient):
    """Verify real-time stock updates from Shopify webhook."""
    sku = "ZEN-MAT-01"
    new_available = 47

    payload = {
        "inventory_item_id": "inv_item_999",
        "sku": sku,
        "available": new_available,
    }
    resp = await async_client.post("/api/v1/webhooks/shopify/inventory", json=payload)
    assert resp.status_code == 200
    assert resp.json()["status"] == "success"

    # Verify inventory changed in catalog store
    prod = catalog_store.get_product_by_id_or_sku(sku)
    assert prod is not None
    variant = next(v for v in prod.variants if v.sku == sku)
    assert variant.inventory_quantity == new_available


@pytest.mark.asyncio
async def test_abandoned_cart_recovery_endpoint(async_client: AsyncClient):
    """Verify automated recovery flow triggered via API."""
    customer_id = "recovery_cust_77"

    # Seed an abandoned cart with items
    prod = catalog_store.list_all_products()[0]
    v = prod.get_primary_variant()
    cart = CartState(
        cart_id=f"cart_{customer_id}",
        customer_id=customer_id,
        items=[
            CartItem(
                product_id=prod.product_id,
                variant_id=v.variant_id,
                sku=v.sku,
                title=prod.title,
                quantity=1,
                unit_price=v.price,
                cogs=v.cogs,
            )
        ],
    )
    await state_store.save_customer_cart(customer_id, cart)

    # Trigger recovery endpoint
    req_payload = {
        "customer_id": customer_id,
        "channel": "whatsapp",
        "idle_minutes": 45,
        "customer_ltv_tier": "repeat",
    }
    response = await async_client.post("/api/v1/recovery/trigger", json=req_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["recovered"] is True
    assert data["discount_code"] is not None
    assert data["checkout_url"] is not None
    assert "cart" in data["checkout_url"]
