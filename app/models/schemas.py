"""Pydantic v2 API request and response schemas."""

from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from app.models.domain import CartState, ChannelType, IntentType


class InboundMessageRequest(BaseModel):
    """Payload received from omni-channel customer webhook or chat widget."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    customer_id: str = Field(..., description="Unique customer identifier (phone, handle, or cookie)")
    channel: ChannelType = Field(default=ChannelType.WHATSAPP, description="Originating channel")
    message_text: str = Field(..., min_length=1, max_length=4096, description="Inbound text content")
    session_id: str | None = Field(default=None, description="Optional conversation session ID")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Channel-specific metadata")


class AgentResponse(BaseModel):
    """Standardized response emitted by the autonomous sales agent."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    session_id: str
    customer_id: str
    channel: ChannelType
    reply_text: str
    intent: IntentType
    intent_confidence: float
    cart: CartState
    recommended_products: list[dict[str, Any]] = Field(default_factory=list)
    discount_code: str | None = None
    checkout_url: str | None = None
    escalated_to_human: bool = False
    latency_ms: float = Field(ge=0.0)


class ShopifyInventoryWebhook(BaseModel):
    """Inbound webhook payload from Shopify when inventory levels change."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    inventory_item_id: str
    sku: str
    available: int
    updated_at: str | None = None


class AbandonedCartTriggerRequest(BaseModel):
    """Request payload to evaluate and dispatch abandoned cart recovery."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    customer_id: str
    channel: ChannelType = Field(default=ChannelType.WHATSAPP)
    idle_minutes: int = Field(default=30, ge=1)
    customer_ltv_tier: str = Field(default="standard", description="standard, repeat, or vip")


class AbandonedCartRecoveryResponse(BaseModel):
    """Outcome of an abandoned cart recovery run."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    customer_id: str
    recovered: bool
    message_dispatched: str
    discount_code: str | None = None
    discount_pct: float = 0.0
    checkout_url: str | None = None
    cart_subtotal: float = 0.0
    cart_final_total: float = 0.0
