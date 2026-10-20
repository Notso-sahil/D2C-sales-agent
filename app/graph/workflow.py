"""Compiled LangGraph state machine orchestrating omni-channel customer interactions."""

import time
import uuid
from typing import Any
from langgraph.graph import END, START, StateGraph
from app.core.logging import Timer, get_logger
from app.graph.nodes import (
    cart_and_bundle_node,
    catalog_discovery_node,
    checkout_generation_node,
    human_escalation_node,
    load_session_and_guardrail_node,
    objection_and_discount_node,
    response_verification_and_persist_node,
)
from app.graph.state import AgentState
from app.models.domain import CartState, ChannelType, IntentType
from app.models.schemas import AgentResponse

logger = get_logger("workflow")


def route_by_intent_and_safety(state: AgentState) -> str:
    """Pure conditional edge routing based on brand safety evaluation and customer intent."""
    guardrail = state.get("guardrail", {})

    # Check hard escalation triggers
    if (
        state.get("escalated_to_human", False)
        or guardrail.get("is_adversarial", False)
        or guardrail.get("requires_human_escalation", False)
        or guardrail.get("intent_confidence", 1.0) < 0.75
    ):
        return "human_escalation"

    intent = guardrail.get("intent")
    # Convert enum or string
    intent_val = intent.value if isinstance(intent, IntentType) else str(intent)

    if intent_val in (
        IntentType.CATALOG_DISCOVERY.value,
        IntentType.PRODUCT_INQUIRY.value,
        IntentType.ORDER_SUPPORT.value,
    ):
        return "catalog_discovery"

    if intent_val in (
        IntentType.CART_MANAGEMENT.value,
        IntentType.BUNDLE_RECOMMENDATION.value,
    ):
        return "cart_and_bundle"

    if intent_val == IntentType.PRICE_OBJECTION.value:
        return "objection_and_discount"

    if intent_val == IntentType.CHECKOUT_REQUEST.value:
        return "checkout_generation"

    return "catalog_discovery"


def build_sales_agent_graph() -> StateGraph:
    """Construct and compile the omni-channel sales LangGraph workflow."""
    builder = StateGraph(AgentState)

    # Register nodes
    builder.add_node("load_session_and_guardrail", load_session_and_guardrail_node)
    builder.add_node("catalog_discovery", catalog_discovery_node)
    builder.add_node("cart_and_bundle", cart_and_bundle_node)
    builder.add_node("objection_and_discount", objection_and_discount_node)
    builder.add_node("checkout_generation", checkout_generation_node)
    builder.add_node("human_escalation", human_escalation_node)
    builder.add_node("response_verification_and_persist", response_verification_and_persist_node)

    # Entry edge
    builder.add_edge(START, "load_session_and_guardrail")

    # Intent and safety conditional routing
    builder.add_conditional_edges(
        "load_session_and_guardrail",
        route_by_intent_and_safety,
        {
            "human_escalation": "human_escalation",
            "catalog_discovery": "catalog_discovery",
            "cart_and_bundle": "cart_and_bundle",
            "objection_and_discount": "objection_and_discount",
            "checkout_generation": "checkout_generation",
        },
    )

    # Functional convergence to verification and persistence
    builder.add_edge("catalog_discovery", "response_verification_and_persist")
    builder.add_edge("cart_and_bundle", "response_verification_and_persist")
    builder.add_edge("objection_and_discount", "response_verification_and_persist")
    builder.add_edge("checkout_generation", "response_verification_and_persist")
    builder.add_edge("human_escalation", "response_verification_and_persist")

    # Terminal edge
    builder.add_edge("response_verification_and_persist", END)

    return builder.compile()


# Compile global workflow singleton
sales_agent_workflow = build_sales_agent_graph()


async def run_sales_agent_turn(
    customer_id: str,
    channel: str,
    message_text: str,
    session_id: str | None = None,
) -> AgentResponse:
    """Execute a single conversational turn through the compiled LangGraph engine."""
    with Timer("sales_agent_turn") as timer:
        active_session_id = session_id or f"sess_{uuid.uuid4().hex[:12]}"

        # Initialize input state
        initial_state: AgentState = {
            "session_id": active_session_id,
            "customer_id": customer_id,
            "channel": channel,
            "message_text": message_text,
            "customer_tier": "standard",
            "conversation_history": [],
            "intent_history": [],
            "guardrail": {},
            "cart": {},
            "retrieved_products": [],
            "discount_offer": None,
            "checkout_url": None,
            "reply_text": "",
            "escalated_to_human": False,
        }

        # Execute through LangGraph state machine
        final_state: dict[str, Any] = await sales_agent_workflow.ainvoke(initial_state)

    raw_cart = final_state.get("cart", {})
    cart = CartState.model_validate(raw_cart) if isinstance(raw_cart, dict) else CartState(
        cart_id=f"cart_{customer_id}", customer_id=customer_id
    )

    guardrail = final_state.get("guardrail", {})
    intent_val = guardrail.get("intent", IntentType.CATALOG_DISCOVERY)
    intent_enum = intent_val if isinstance(intent_val, IntentType) else IntentType(str(intent_val))

    channel_enum = ChannelType(channel.lower()) if channel.lower() in [c.value for c in ChannelType] else ChannelType.WHATSAPP

    discount_offer = final_state.get("discount_offer")
    discount_code = discount_offer.get("code") if isinstance(discount_offer, dict) else cart.applied_discount_code

    return AgentResponse(
        session_id=active_session_id,
        customer_id=customer_id,
        channel=channel_enum,
        reply_text=final_state.get("reply_text", ""),
        intent=intent_enum,
        intent_confidence=guardrail.get("intent_confidence", 0.90),
        cart=cart,
        recommended_products=final_state.get("retrieved_products", []),
        discount_code=discount_code,
        checkout_url=final_state.get("checkout_url") or cart.checkout_url,
        escalated_to_human=final_state.get("escalated_to_human", False),
        latency_ms=round(timer.elapsed_ms, 2),
    )
