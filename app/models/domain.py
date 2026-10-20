"""Domain entities and business models using strict Pydantic v2."""

import time
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class ChannelType(str, Enum):
    """Supported omni-channel customer interaction channels."""

    WHATSAPP = "whatsapp"
    INSTAGRAM = "instagram"
    WEB = "web"
    SMS = "sms"
    EMAIL = "email"


class IntentType(str, Enum):
    """Categorized conversational intent types."""

    CATALOG_DISCOVERY = "catalog_discovery"
    PRODUCT_INQUIRY = "product_inquiry"
    BUNDLE_RECOMMENDATION = "bundle_recommendation"
    CART_MANAGEMENT = "cart_management"
    PRICE_OBJECTION = "price_objection"
    CHECKOUT_REQUEST = "checkout_request"
    ORDER_SUPPORT = "order_support"
    HUMAN_ESCALATION = "human_escalation"
    ADVERSARIAL_BLOCKED = "adversarial_blocked"


class ProductVariant(BaseModel):
    """Single purchasable product variant with exact pricing and inventory."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    variant_id: str
    sku: str
    title: str
    price: float = Field(ge=0.0)
    compare_at_price: float | None = None
    cogs: float = Field(ge=0.0, description="Cost of Goods Sold for margin floor guardrails")
    inventory_quantity: int = Field(default=0, ge=0)
    attributes: dict[str, str] = Field(default_factory=dict)


class Product(BaseModel):
    """Rich product catalog entity with variants and semantic vector embedding."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    product_id: str
    handle: str
    title: str
    description: str
    category: str
    tags: list[str] = Field(default_factory=list)
    features: list[str] = Field(default_factory=list)
    variants: list[ProductVariant] = Field(default_factory=list)
    embedding: list[float] = Field(default_factory=list)

    def get_primary_variant(self) -> ProductVariant | None:
        """Return the default/primary variant for this product."""
        return self.variants[0] if self.variants else None

    def is_in_stock(self) -> bool:
        """Check if any variant currently has positive stock."""
        return any(v.inventory_quantity > 0 for v in self.variants)


class CartItem(BaseModel):
    """Individual item line inside a customer's shopping cart."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    product_id: str
    variant_id: str
    sku: str
    title: str
    quantity: int = Field(default=1, ge=1)
    unit_price: float = Field(ge=0.0)
    cogs: float = Field(ge=0.0)

    def total_price(self) -> float:
        """Line item total revenue."""
        return round(self.unit_price * self.quantity, 2)

    def total_cogs(self) -> float:
        """Line item total COGS."""
        return round(self.cogs * self.quantity, 2)


class CartState(BaseModel):
    """Persistent omni-channel shopping cart with dynamic margin accounting."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    cart_id: str
    customer_id: str
    items: list[CartItem] = Field(default_factory=list)
    applied_discount_code: str | None = None
    discount_pct: float = Field(default=0.0, ge=0.0, le=1.0)
    checkout_url: str | None = None
    updated_at: float = Field(default_factory=time.time)

    def subtotal(self) -> float:
        """Compute undiscounted subtotal before savings."""
        return round(sum(item.total_price() for item in self.items), 2)

    def total_cogs(self) -> float:
        """Compute total cost of goods sold for items in cart."""
        return round(sum(item.total_cogs() for item in self.items), 2)

    def discount_amount(self) -> float:
        """Compute dollar savings based on applied discount percentage."""
        return round(self.subtotal() * self.discount_pct, 2)

    def final_total(self) -> float:
        """Compute final payable total after margin-verified discount."""
        return round(max(0.0, self.subtotal() - self.discount_amount()), 2)

    def gross_margin(self) -> float:
        """Compute the gross margin of the cart after discount."""
        final = self.final_total()
        if final <= 0.0:
            return 0.0
        return round((final - self.total_cogs()) / final, 4)


class GuardrailAssessment(BaseModel):
    """Evaluation result from BrandSafetyGuardrail."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    is_safe: bool
    is_adversarial: bool = False
    toxicity_score: float = Field(default=0.0, ge=0.0, le=1.0)
    sentiment_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    intent: IntentType
    intent_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    violation_reason: str | None = None
    requires_human_escalation: bool = False
