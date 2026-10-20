"""Abandoned cart detection and automated margin-safe recovery service."""

import time
from typing import Any
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import CartState, ChannelType
from app.models.schemas import AbandonedCartRecoveryResponse
from app.services.discount_engine import discount_engine
from app.services.meta_messaging import dispatcher
from app.services.redis_store import state_store
from app.services.shopify_client import shopify_client

logger = get_logger("cart_recovery")


class AbandonedCartRecoveryService:
    """Monitors stalled checkouts and executes automated personalized recovery flows."""

    def __init__(self):
        self.store = state_store
        self.discount_engine = discount_engine
        self.shopify = shopify_client
        self.dispatcher = dispatcher

    async def process_recovery_for_customer(
        self,
        customer_id: str,
        channel: ChannelType = ChannelType.WHATSAPP,
        customer_tier: str = "standard",
        idle_minutes: int = 30,
    ) -> AbandonedCartRecoveryResponse:
        """Evaluate abandoned cart for a customer and dispatch personalized recovery message."""
        state = await self.store.get_customer_state(customer_id)
        cart = await self.store.get_customer_cart(customer_id)

        if not cart.items:
            logger.info(f"Customer {customer_id} has empty cart; no recovery required.")
            return AbandonedCartRecoveryResponse(
                customer_id=customer_id,
                recovered=False,
                message_dispatched="Cart is empty; no recovery trigger sent.",
                cart_subtotal=0.0,
                cart_final_total=0.0,
            )

        # Calculate margin-safe recovery discount
        discount_pct, discount_code = self.discount_engine.calculate_margin_safe_discount(
            cart=cart,
            customer_tier=customer_tier,
            is_price_objection=False,
            is_abandoned_cart=True,
        )

        if discount_pct > 0.0 and discount_code:
            cart = self.discount_engine.apply_discount_to_cart(cart, discount_pct, discount_code)

        # Generate checkout permalink with discount
        channel_str = channel.value if isinstance(channel, ChannelType) else str(channel)
        checkout_url = self.shopify.generate_checkout_url(cart, channel=channel_str)
        cart.checkout_url = checkout_url

        # Persist updated cart
        await self.store.save_customer_cart(customer_id, cart)

        # Compose high-converting recovery message
        item_names = ", ".join(f"{it.title} (x{it.quantity})" for it in cart.items)
        if discount_pct > 0.0 and discount_code:
            discount_int = int(round(discount_pct * 100))
            message = (
                f"Hey! We noticed you left {item_names} in your cart. "
                f"To help you get started, we've unlocked an exclusive {discount_int}% off "
                f"with code {discount_code}! "
                f"Subtotal: ${cart.subtotal():.2f} -> Your price: ${cart.final_total():.2f}. "
                f"Complete your order here: {checkout_url}"
            )
        else:
            message = (
                f"Hey! Your items ({item_names}) are reserved and ready for you. "
                f"Your order total is ${cart.final_total():.2f}. "
                f"Complete your order here: {checkout_url}"
            )

        # Dispatch outbound communication
        await self.dispatcher.dispatch_message(
            customer_id=customer_id,
            channel=channel,
            message_text=message,
            metadata={"type": "abandoned_cart_recovery", "cart_id": cart.cart_id},
        )

        logger.info(f"Dispatched abandoned cart recovery to {customer_id} on {channel_str}")

        return AbandonedCartRecoveryResponse(
            customer_id=customer_id,
            recovered=True,
            message_dispatched=message,
            discount_code=discount_code,
            discount_pct=discount_pct,
            checkout_url=checkout_url,
            cart_subtotal=cart.subtotal(),
            cart_final_total=cart.final_total(),
        )

    async def run_batch_recovery(self, idle_minutes: int = 30) -> list[AbandonedCartRecoveryResponse]:
        """Scan registry for all abandoned carts and process recovery for each."""
        candidates = await self.store.list_abandoned_customers()
        results: list[AbandonedCartRecoveryResponse] = []
        for customer_id in candidates:
            res = await self.process_recovery_for_customer(
                customer_id=customer_id,
                idle_minutes=idle_minutes,
            )
            results.append(res)
        return results


# Global recovery service singleton
recovery_service = AbandonedCartRecoveryService()
