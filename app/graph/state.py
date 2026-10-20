"""LangGraph agent state schema for omni-channel sales orchestration."""

from typing import Any, TypedDict


class AgentState(TypedDict):
    """Execution state passed through the LangGraph state machine."""

    session_id: str
    customer_id: str
    channel: str
    message_text: str
    customer_tier: str
    conversation_history: list[dict[str, str]]
    intent_history: list[str]
    guardrail: dict[str, Any]
    cart: dict[str, Any]
    retrieved_products: list[dict[str, Any]]
    discount_offer: dict[str, Any] | None
    checkout_url: str | None
    reply_text: str
    escalated_to_human: bool
