"""LangGraph workflow node implementations for autonomous omni-channel sales."""

import re
import uuid
from typing import Any
from app.core.logging import get_logger
from app.graph.state import AgentState
from app.models.domain import CartItem, CartState, IntentType, Product
from app.services.discount_engine import discount_engine
from app.services.guardrails import guardrail_engine
from app.services.redis_store import state_store
from app.services.shopify_client import shopify_client
from app.services.vector_catalog import catalog_store

logger = get_logger("graph_nodes")


async def load_session_and_guardrail_node(state: AgentState) -> dict[str, Any]:
    """Load existing customer session and evaluate brand safety guardrails."""
    customer_id = state["customer_id"]
    message_text = state["message_text"]

    # Load persisted customer session
    session_data = await state_store.get_customer_state(customer_id)
    raw_cart = session_data.get("cart")
    if isinstance(raw_cart, dict):
        cart = CartState.model_validate(raw_cart)
    else:
        cart = CartState(cart_id=f"cart_{customer_id}", customer_id=customer_id)

    # Evaluate safety and intent
    assessment = guardrail_engine.evaluate_input(message_text)

    history = session_data.get("conversation_history", [])
    intents = session_data.get("intent_history", [])

    return {
        "customer_tier": session_data.get("customer_tier", "standard"),
        "conversation_history": history,
        "intent_history": intents,
        "guardrail": assessment.model_dump(),
        "cart": cart.model_dump(),
        "escalated_to_human": assessment.requires_human_escalation,
    }


async def catalog_discovery_node(state: AgentState) -> dict[str, Any]:
    """Retrieve grounded product recommendations and stock verification."""
    query = state["message_text"]
    products = catalog_store.search_products(query=query, top_k=2, in_stock_only=True)

    if not products:
        products = catalog_store.list_all_products()[:2]

    retrieved_data: list[dict[str, Any]] = []
    lines: list[str] = ["Here are our top recommended formulas for you:"]

    for prod in products:
        variant = prod.get_primary_variant()
        if not variant:
            continue
        in_stock, available = shopify_client.verify_stock(variant.sku, 1)
        stock_status = "In Stock" if in_stock else "Backorder"

        desc_short = prod.description[:110]
        if len(prod.description) > 110:
            desc_short += "..."

        lines.append(
            f"• **{prod.title}** (${variant.price:.2f}) - {desc_short} [{stock_status}]"
        )
        retrieved_data.append(prod.model_dump())

    lines.append("\nWould you like me to add one of these to your bag, or recommend a complementary pairing?")
    reply = "\n".join(lines)

    return {
        "retrieved_products": retrieved_data,
        "reply_text": reply,
    }


async def cart_and_bundle_node(state: AgentState) -> dict[str, Any]:
    """Handle cart modifications and curated cross-sell bundle recommendations."""
    raw_cart = state.get("cart", {})
    cart = CartState.model_validate(raw_cart) if isinstance(raw_cart, dict) else CartState(
        cart_id=f"cart_{state['customer_id']}", customer_id=state["customer_id"]
    )
    message_lower = state["message_text"].lower()

    # Case A: Bundle recommendation intent
    if "bundle" in message_lower or "routine" in message_lower or "pair" in message_lower:
        primary_id = cart.items[0].product_id if cart.items else "prod_1"
        primary_prod = catalog_store.get_product_by_id_or_sku(primary_id)
        bundle_products = catalog_store.recommend_bundle(primary_id)

        lines = [f"For the ultimate daily routine paired with **{primary_prod.title if primary_prod else 'your regimen'}**, we recommend:"]
        for bp in bundle_products:
            v = bp.get_primary_variant()
            if v:
                lines.append(f"• **{bp.title}** (${v.price:.2f}): {bp.features[0] if bp.features else bp.description[:60]}")
        lines.append("\nWould you like to bundle these together for your order?")
        return {"reply_text": "\n".join(lines)}

    # Case B: Add item to cart
    matched_product: Product | None = None
    all_products = catalog_store.list_all_products()

    # Check for direct keyword matches in catalog
    for p in all_products:
        p_keywords = [p.title.lower(), p.handle.lower()] + [t.lower() for t in p.tags]
        if any(kw in message_lower for kw in p_keywords if len(kw) > 3):
            matched_product = p
            break

    # If no specific product mentioned in text, fallback to first retrieved or default
    if not matched_product:
        retrieved = state.get("retrieved_products", [])
        if retrieved:
            matched_product = Product.model_validate(retrieved[0])
        else:
            matched_product = all_products[0]

    primary_variant = matched_product.get_primary_variant()
    if not primary_variant:
        return {"reply_text": "I'm sorry, that product variant is currently unavailable."}

    # Verify real-time stock
    in_stock, available_qty = shopify_client.verify_stock(primary_variant.sku, 1)
    if not in_stock:
        return {
            "reply_text": f"Sorry! **{matched_product.title}** is currently out of stock. Would you like me to notify you when it's back?"
        }

    # Extract quantity from message if specified (e.g. "add 2")
    qty_match = re.search(r"\b(?:add\s+)?(\d+)\b", message_lower)
    quantity = int(qty_match.group(1)) if qty_match and int(qty_match.group(1)) in range(1, 10) else 1

    # Check if item is already in cart
    existing_item = next((it for it in cart.items if it.sku == primary_variant.sku), None)
    if existing_item:
        existing_item.quantity += quantity
    else:
        new_item = CartItem(
            product_id=matched_product.product_id,
            variant_id=primary_variant.variant_id,
            sku=primary_variant.sku,
            title=matched_product.title,
            quantity=quantity,
            unit_price=primary_variant.price,
            cogs=primary_variant.cogs,
        )
        cart.items.append(new_item)

    checkout_url = shopify_client.generate_checkout_url(cart, channel=state["channel"])
    cart.checkout_url = checkout_url

    item_summary = ", ".join(f"{it.title} (x{it.quantity})" for it in cart.items)
    reply = (
        f"Added **{matched_product.title}** (x{quantity}) to your bag!\n"
        f"Your Bag: {item_summary}\n"
        f"Subtotal: ${cart.subtotal():.2f}\n"
        f"Ready to checkout? Complete your order here: {checkout_url}"
    )

    return {
        "cart": cart.model_dump(),
        "checkout_url": checkout_url,
        "reply_text": reply,
    }


async def objection_and_discount_node(state: AgentState) -> dict[str, Any]:
    """Handle price objections within mathematical gross-margin guardrails."""
    raw_cart = state.get("cart", {})
    cart = CartState.model_validate(raw_cart) if isinstance(raw_cart, dict) else CartState(
        cart_id=f"cart_{state['customer_id']}", customer_id=state["customer_id"]
    )

    # Ensure cart has at least 1 item for price calculation
    if not cart.items:
        default_prod = catalog_store.list_all_products()[0]
        v = default_prod.get_primary_variant()
        if v:
            cart.items.append(
                CartItem(
                    product_id=default_prod.product_id,
                    variant_id=v.variant_id,
                    sku=v.sku,
                    title=default_prod.title,
                    quantity=1,
                    unit_price=v.price,
                    cogs=v.cogs,
                )
            )

    tier = state.get("customer_tier", "standard")
    message_text = state["message_text"]

    # Check if customer provided a specific promo code
    code_match = re.search(r"\b([A-Z0-9]{4,15})\b", message_text.upper())
    applied_discount_pct = 0.0
    discount_code: str | None = None

    if code_match:
        cand_code = code_match.group(1)
        valid, pct, msg = discount_engine.validate_coupon_code(cart, cand_code)
        if valid:
            applied_discount_pct = pct
            discount_code = cand_code

    # If no valid code provided, compute margin-safe objection discount
    if applied_discount_pct <= 0.0:
        applied_discount_pct, discount_code = discount_engine.calculate_margin_safe_discount(
            cart=cart,
            customer_tier=tier,
            is_price_objection=True,
            is_abandoned_cart=False,
        )

    if applied_discount_pct > 0.0 and discount_code:
        cart = discount_engine.apply_discount_to_cart(cart, applied_discount_pct, discount_code)
        checkout_url = shopify_client.generate_checkout_url(cart, channel=state["channel"])
        cart.checkout_url = checkout_url

        discount_int = int(round(applied_discount_pct * 100))
        reply = (
            f"We completely understand price is an important factor. To make your decision easier, "
            f"we've applied a special {discount_int}% margin-safe savings with code **{discount_code}**!\n"
            f"• Original Subtotal: ${cart.subtotal():.2f}\n"
            f"• Your Price: ${cart.final_total():.2f} (You save ${cart.discount_amount():.2f})\n"
            f"You can secure this price directly via your checkout link: {checkout_url}"
        )
    else:
        checkout_url = shopify_client.generate_checkout_url(cart, channel=state["channel"])
        cart.checkout_url = checkout_url
        reply = (
            f"Our formulas use clinical-grade active ingredients at high concentrations, "
            f"which is why they deliver lasting results without filler ingredients. "
            f"Your current total is ${cart.final_total():.2f}. "
            f"You can complete your order directly here: {checkout_url}"
        )

    return {
        "cart": cart.model_dump(),
        "checkout_url": checkout_url,
        "discount_offer": {"code": discount_code, "pct": applied_discount_pct} if discount_code else None,
        "reply_text": reply,
    }


async def checkout_generation_node(state: AgentState) -> dict[str, Any]:
    """Generate deterministic pre-filled Shopify checkout link."""
    raw_cart = state.get("cart", {})
    cart = CartState.model_validate(raw_cart) if isinstance(raw_cart, dict) else CartState(
        cart_id=f"cart_{state['customer_id']}", customer_id=state["customer_id"]
    )

    # If cart is empty, add primary bestseller
    if not cart.items:
        p = catalog_store.list_all_products()[0]
        v = p.get_primary_variant()
        if v:
            cart.items.append(
                CartItem(
                    product_id=p.product_id,
                    variant_id=v.variant_id,
                    sku=v.sku,
                    title=p.title,
                    quantity=1,
                    unit_price=v.price,
                    cogs=v.cogs,
                )
            )

    checkout_url = shopify_client.generate_checkout_url(cart, channel=state["channel"])
    cart.checkout_url = checkout_url

    items_str = ", ".join(f"{it.title} (x{it.quantity})" for it in cart.items)
    discount_str = f" (Includes {cart.applied_discount_code})" if cart.applied_discount_code else ""

    reply = (
        f"Your order is ready! Here is your pre-filled checkout link:\n"
        f"• Items: {items_str}\n"
        f"• Total Payable: ${cart.final_total():.2f}{discount_str}\n"
        f"Complete your purchase securely here: {checkout_url}"
    )

    return {
        "cart": cart.model_dump(),
        "checkout_url": checkout_url,
        "reply_text": reply,
    }


async def human_escalation_node(state: AgentState) -> dict[str, Any]:
    """Safely halt automated sales and perform empathetic handoff with zero speculation."""
    guardrail = state.get("guardrail", {})
    reason = guardrail.get("violation_reason", "General escalation")

    logger.warning(f"Escalating customer {state['customer_id']} to human support: {reason}")

    reply = (
        "Thank you for contacting us. I am connecting you directly with our senior support team "
        "who will review your inquiry and assist you personally. A specialist will respond shortly."
    )

    return {
        "escalated_to_human": True,
        "reply_text": reply,
    }


async def response_verification_and_persist_node(state: AgentState) -> dict[str, Any]:
    """Verify output grounding and persist omni-channel customer state."""
    raw_cart = state.get("cart", {})
    cart = CartState.model_validate(raw_cart) if isinstance(raw_cart, dict) else CartState(
        cart_id=f"cart_{state['customer_id']}", customer_id=state["customer_id"]
    )

    all_products = catalog_store.list_all_products()
    reply_text = state.get("reply_text", "")

    # Output grounding verification
    is_grounded, grounding_msg = guardrail_engine.verify_output_grounding(
        reply_text=reply_text,
        valid_products=all_products,
        cart=cart,
    )

    if not is_grounded:
        logger.error(f"Grounding verification failure: {grounding_msg}. Sanitizing response.")
        # Sanitize reply to prevent unverified claims
        checkout_url = shopify_client.generate_checkout_url(cart, channel=state["channel"])
        reply_text = (
            f"Here is your active order link for our authentic formulas: {checkout_url}"
        )

    # Persist updated session and cart to cross-channel store
    customer_id = state["customer_id"]
    await state_store.save_customer_cart(customer_id, cart)
    await state_store.append_history(
        customer_id=customer_id,
        role="user",
        content=state["message_text"],
        intent=state.get("guardrail", {}).get("intent"),
    )
    await state_store.append_history(
        customer_id=customer_id,
        role="assistant",
        content=reply_text,
    )

    return {
        "reply_text": reply_text,
    }
