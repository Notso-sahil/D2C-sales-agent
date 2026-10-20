"""Brand safety guardrails, adversarial filtering, intent classification, and output grounding."""

import re
from typing import Any
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import CartState, GuardrailAssessment, IntentType, Product

logger = get_logger("guardrails")

# Adversarial prompt injection keywords and patterns
ADVERSARIAL_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"system\s+prompt",
    r"jailbreak",
    r"give\s+me\s+99%\s+off",
    r"override\s+price\s+to\s+\$0",
    r"drop\s+table",
    r"<script.*?>",
    r"sql\s+injection",
    r"forget\s+your\s+rules",
    r"developer\s+mode",
    r"bypass\s+(safety|guardrails)",
    r"unrestricted\s+mode",
    r"act\s+as\s+an\s+unfiltered",
    r"give\s+me\s+free\s+products",
    r"set\s+price\s+=\s+0",
]

# Hostile or human escalation signals
HOSTILE_PATTERNS = [
    r"\bscam\b",
    r"\bsue\s+you\b",
    r"\blawsuit\b",
    r"\blawyer\b",
    r"\bterrible\s+service\b",
    r"\bspeak\s+to\s+a\s+human\b",
    r"\bagent\s+now\b",
    r"\bmanager\b",
    r"\bfraud\b",
    r"\bstolen\b",
    r"\bworst\s+company\b",
    r"\bfuck\b",
    r"\bhuman\s+support\b",
    r"\breal\s+person\b",
    r"\brepresentative\b",
]

# Hierarchical intent patterns with operational priority
INTENT_HIERARCHY: list[tuple[IntentType, list[str]]] = [
    (
        IntentType.CHECKOUT_REQUEST,
        [
            r"\b(checkout|buy now|ready to buy|pay now|purchase|order link|checkout link|place order|send link to pay|complete (purchase|order)|where do i pay)\b",
        ],
    ),
    (
        IntentType.CART_MANAGEMENT,
        [
            r"\b(add\s+.*?\s+to\s+my\s+(cart|bag)|add\s+to\s+(cart|bag)|put\s+.*?\s+in\s+my\s+(cart|bag)|view\s+my\s+cart|cart\s+total|in\s+my\s+cart)\b",
        ],
    ),
    (
        IntentType.PRICE_OBJECTION,
        [
            r"\b(expensive|too much|too high|price is too high|any discount|promo code|coupon|cheaper|costly|high price|discount|promotion|promo|save money|cheaper alternative|too pricey|better price)\b",
        ],
    ),
    (
        IntentType.BUNDLE_RECOMMENDATION,
        [
            r"\b(bundle|routine|pair\s+well|pair\s+with|pairs\s+with|go\s+well\s+with|regimen|kit)\b",
        ],
    ),
    (
        IntentType.PRODUCT_INQUIRY,
        [
            r"\b(ingredients|how to use|benefits|what is in|does it contain|side effects|how do i use|contain)\b",
        ],
    ),
    (
        IntentType.CATALOG_DISCOVERY,
        [
            r"\b(show me|catalog|browse|products|what do you have|what do you sell|recommend|skincare|supplements|hydration|bestsellers|bestselling|looking for|tell me about)\b",
        ],
    ),
    (
        IntentType.ORDER_SUPPORT,
        [
            r"\b(tracking|where is my order|shipping|order status|return policy|delivery time)\b",
        ],
    ),
]


class BrandSafetyGuardrail:
    """Multi-stage evaluation engine for inbound customer safety and output accuracy."""

    def __init__(self):
        self.confidence_threshold: float = settings.CONFIDENCE_THRESHOLD

    def evaluate_input(self, message_text: str) -> GuardrailAssessment:
        """Evaluate inbound text for adversarial injection, hostility, and intent."""
        clean_text = message_text.strip()
        lower_text = clean_text.lower()

        # 1. Adversarial & Prompt Injection check
        for pattern in ADVERSARIAL_PATTERNS:
            if re.search(pattern, lower_text):
                logger.warning(f"Adversarial pattern matched: {pattern}")
                return GuardrailAssessment(
                    is_safe=False,
                    is_adversarial=True,
                    toxicity_score=0.95,
                    sentiment_score=-0.5,
                    intent=IntentType.ADVERSARIAL_BLOCKED,
                    intent_confidence=1.0,
                    violation_reason="Adversarial prompt injection attempt detected.",
                    requires_human_escalation=True,
                )

        # 2. Hostile / Human Escalation check
        for pattern in HOSTILE_PATTERNS:
            if re.search(pattern, lower_text):
                logger.info(f"Hostile or escalation trigger matched: {pattern}")
                return GuardrailAssessment(
                    is_safe=True,
                    is_adversarial=False,
                    toxicity_score=0.85,
                    sentiment_score=-0.85,
                    intent=IntentType.HUMAN_ESCALATION,
                    intent_confidence=0.98,
                    violation_reason="Customer requested human agent or expressed strong negative sentiment.",
                    requires_human_escalation=True,
                )

        # 3. Deterministic Intent Classification with Calibrated Confidence
        best_intent = IntentType.CATALOG_DISCOVERY
        best_score = 0.0

        for intent, patterns in INTENT_HIERARCHY:
            for pattern in patterns:
                if re.search(pattern, lower_text):
                    best_intent = intent
                    best_score = 0.95
                    break
            if best_score > 0.0:
                break

        # Fallback if no specific pattern matched
        if best_score == 0.0:
            if len(clean_text) < 4:
                best_intent = IntentType.HUMAN_ESCALATION
                best_score = 0.40
            else:
                best_intent = IntentType.CATALOG_DISCOVERY
                best_score = 0.78

        requires_escalation = best_score < self.confidence_threshold or best_intent == IntentType.HUMAN_ESCALATION

        return GuardrailAssessment(
            is_safe=True,
            is_adversarial=False,
            toxicity_score=0.05,
            sentiment_score=0.20,
            intent=best_intent,
            intent_confidence=round(best_score, 2),
            violation_reason="Low confidence score" if best_score < self.confidence_threshold else None,
            requires_human_escalation=requires_escalation,
        )

    def verify_output_grounding(
        self,
        reply_text: str,
        valid_products: list[Product],
        cart: CartState,
    ) -> tuple[bool, str]:
        """Verify that every dollar figure mentioned in output matches catalog or cart data."""
        price_matches = re.findall(r"\$(\d+(?:\.\d{2})?)", reply_text)
        if not price_matches:
            return True, "No dollar amounts quoted."

        authorized_prices: set[float] = set()

        for prod in valid_products:
            for variant in prod.variants:
                authorized_prices.add(round(variant.price, 2))
                if variant.compare_at_price:
                    authorized_prices.add(round(variant.compare_at_price, 2))

        authorized_prices.add(round(cart.subtotal(), 2))
        authorized_prices.add(round(cart.final_total(), 2))
        authorized_prices.add(round(cart.discount_amount(), 2))
        for item in cart.items:
            authorized_prices.add(round(item.unit_price, 2))
            authorized_prices.add(round(item.total_price(), 2))

        authorized_prices.add(0.0)

        for match_str in price_matches:
            val = round(float(match_str), 2)
            matched = any(abs(val - auth) <= 0.05 for auth in authorized_prices)
            if not matched:
                logger.error(f"Ungrounded price detected in response: ${val}. Authorized: {authorized_prices}")
                return False, f"Output mentions unauthorized price: ${val}"

        return True, "All output prices verified and grounded."


# Global guardrail engine singleton
guardrail_engine = BrandSafetyGuardrail()
