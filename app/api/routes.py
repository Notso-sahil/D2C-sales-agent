"""FastAPI API routes for omni-channel messaging, webhooks, and recovery."""

import json
from typing import Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import verify_meta_signature, verify_shopify_signature
from app.graph.workflow import run_sales_agent_turn
from app.models.domain import ChannelType
from app.models.schemas import (
    AbandonedCartRecoveryResponse,
    AbandonedCartTriggerRequest,
    AgentResponse,
    InboundMessageRequest,
    ShopifyInventoryWebhook,
)
from app.services.cart_recovery import recovery_service
from app.services.meta_messaging import dispatcher
from app.services.redis_store import state_store
from app.services.vector_catalog import catalog_store

logger = get_logger("routes")

router = APIRouter()


@router.get("/health", status_code=status.HTTP_200_OK)
async def health_check() -> dict[str, Any]:
    """Health status and runtime readiness check."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "mode": "mock" if settings.USE_MOCK_SERVICES else "live",
        "benchmark_ready": True,
    }


@router.post("/api/v1/chat/message", response_model=AgentResponse, status_code=status.HTTP_200_OK)
async def handle_inbound_chat_message(request: InboundMessageRequest) -> AgentResponse:
    """Primary omni-channel conversational endpoint processing inbound customer turns."""
    try:
        response = await run_sales_agent_turn(
            customer_id=request.customer_id,
            channel=request.channel.value,
            message_text=request.message_text,
            session_id=request.session_id,
        )
        return response
    except Exception as e:
        logger.error(f"Error processing chat message: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Conversational pipeline error: {str(e)}",
        )


@router.get("/api/v1/webhooks/meta")
async def verify_meta_webhook(
    hub_mode: str = Query(..., alias="hub.mode"),
    hub_verify_token: str = Query(..., alias="hub.verify_token"),
    hub_challenge: str = Query(..., alias="hub.challenge"),
) -> Response:
    """Meta (WhatsApp Cloud / Instagram DM) webhook challenge handshake verification."""
    if hub_mode == "subscribe" and hub_verify_token == settings.META_VERIFY_TOKEN:
        logger.info("Meta webhook challenge verified successfully")
        return Response(content=hub_challenge, media_type="text/plain")

    logger.warning(f"Meta webhook verification failed: mode={hub_mode}, token={hub_verify_token}")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid verification token")


@router.post("/api/v1/webhooks/meta", status_code=status.HTTP_200_OK)
async def handle_meta_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
) -> dict[str, Any]:
    """Inbound webhook event receiver for WhatsApp and Instagram DMs."""
    body_bytes = await request.body()

    # Verify signature when present
    if x_hub_signature_256:
        is_valid = verify_meta_signature(
            payload_body=body_bytes,
            signature_header=x_hub_signature_256,
            app_secret=settings.META_APP_SECRET,
        )
        if not is_valid:
            logger.error("Meta webhook signature verification failed")
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")

    try:
        data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JSON body")

    # Extract customer message and phone/ID from Meta WhatsApp payload structure
    customer_id = "test_customer"
    message_text = "Hello"
    channel = ChannelType.WHATSAPP

    entry = data.get("entry", [])
    if entry and isinstance(entry, list):
        changes = entry[0].get("changes", [])
        if changes and isinstance(changes, list):
            value = changes[0].get("value", {})
            messages = value.get("messages", [])
            if messages:
                msg = messages[0]
                customer_id = msg.get("from", customer_id)
                message_text = msg.get("text", {}).get("body", message_text)

    # Process through sales agent graph
    agent_response = await run_sales_agent_turn(
        customer_id=customer_id,
        channel=channel.value,
        message_text=message_text,
    )

    # Dispatch outbound reply via Meta Cloud API
    await dispatcher.dispatch_message(
        customer_id=customer_id,
        channel=channel,
        message_text=agent_response.reply_text,
    )

    return {
        "status": "processed",
        "customer_id": customer_id,
        "intent": agent_response.intent.value,
        "escalated": agent_response.escalated_to_human,
    }


@router.post("/api/v1/webhooks/shopify/inventory", status_code=status.HTTP_200_OK)
async def handle_shopify_inventory_webhook(
    request: Request,
    x_shopify_hmac_sha256: str | None = Header(default=None, alias="X-Shopify-Hmac-Sha256"),
) -> dict[str, Any]:
    """Real-time Shopify inventory update webhook handler."""
    body_bytes = await request.body()

    # Verify signature when present
    if x_shopify_hmac_sha256:
        is_valid = verify_shopify_signature(
            payload_body=body_bytes,
            hmac_header=x_shopify_hmac_sha256,
            webhook_secret=settings.SHOPIFY_WEBHOOK_SECRET,
        )
        if not is_valid:
            logger.error("Shopify webhook HMAC verification failed")
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid HMAC signature")

    try:
        data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        webhook_payload = ShopifyInventoryWebhook.model_validate(data)
    except Exception as e:
        logger.error(f"Shopify payload validation failed: {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid payload: {e}")

    updated = catalog_store.update_inventory_by_sku(webhook_payload.sku, webhook_payload.available)

    return {
        "status": "success" if updated else "sku_not_found",
        "sku": webhook_payload.sku,
        "available": webhook_payload.available,
    }


@router.post(
    "/api/v1/recovery/trigger",
    response_model=AbandonedCartRecoveryResponse,
    status_code=status.HTTP_200_OK,
)
async def trigger_abandoned_cart_recovery(
    request: AbandonedCartTriggerRequest,
) -> AbandonedCartRecoveryResponse:
    """Trigger personalized abandoned cart recovery with margin-safe discount."""
    result = await recovery_service.process_recovery_for_customer(
        customer_id=request.customer_id,
        channel=request.channel,
        customer_tier=request.customer_ltv_tier,
        idle_minutes=request.idle_minutes,
    )
    return result


@router.get("/api/v1/session/{customer_id}", status_code=status.HTTP_200_OK)
async def get_customer_session(customer_id: str) -> dict[str, Any]:
    """Retrieve full persisted cross-channel customer session and cart."""
    session_data = await state_store.get_customer_state(customer_id)
    return session_data
