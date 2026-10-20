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

# Intent classification keyword clusters
INTENT_KEYWORDS: dict[IntentType, list[str]] = {
    IntentType.CHECKOUT_REQUEST: [
        "checkout", "buy now", "ready to buy", "pay now", "purchase", "order link",
        "checkout link", "place order", "send link to pay", "complete order",
    ],
    IntentType.PRICE_OBJECTION: [
        "expensive", "too much", "any discount", "promo code", "coupon", "cheaper",
        "costly", "high price", "can i get a discount", "better price", "best deal",
        "save money", "cheaper alternative", "too pricey", "deal",
    ],
    IntentType.BUNDLE_RECOMMENDATION: [
        "bundle", "routine", "pair with", "go well with", "kit", "combination",
        "regimen", "pack", "recommend a bundle", "cross sell", "duo",
    ],
    IntentType.CART_MANAGEMENT: [
        "add to cart", "add 2", "add 1", "add item", "put in cart", "my cart",
        "view cart", "remove from cart", "remove item", "in my cart", "cart total",
    ],
    IntentType.PRODUCT_INQUIRY: [
        "ingredients", "how to use", "benefits", "features", "what is in",
        "peptide cream", "magnesium", "serum", "nootropic", "matcha", "collagen",
        "side effects", "does it contain", "shelf life", "cruelty free", "vegan",
    ],
    IntentType.CATALOG_DISCOVERY: [
        "show me", "catalog", "browse", "products", "what do you have", "what do you sell",
        "recommend", "skincare", "supplements", "hydration", "bestsellers", "options",
        "looking for", "tell me about your",
    ],
    IntentType.ORDER_SUPPORT: [
        "tracking", "where is my order", "shipping", "order status", "return policy",
        "refund", "delivery time", "damaged package",
    ],
}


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

        for intent, keywords in INTENT_KEYWORDS.items():
            matches = 0
            for kw in keywords:
                if kw in lower_text:
                    matches += 1
            if matches > 0:
                # Calculate calibrated confidence score
                score = min(0.99, 0.70 + (matches * 0.10))
                if score > best_score:
                    best_score = score
                    best_intent = intent

        # If zero keyword matches, classify as low-confidence discovery or general inquiry
        if best_score == 0.0:
            if len(clean_text) < 4:
                # Obscure or single token input
                best_intent = IntentType.HUMAN_ESCALATION
                best_score = 0.40
            else:
                best_intent = IntentType.CATALOG_DISCOVERY
                best_score = 0.78  # General browsing confidence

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
        # Find all dollar amounts formatted like $38, $38.00, $9.50, etc.
        price_matches = re.findall(r"\$(\d+(?:\.\d{2})?)", reply_text)
        if not price_matches:
            return True, "No dollar amounts quoted."

        # Compile authorized pool of authentic prices
        authorized_prices: set[float] = set()

        # Add prices from valid products (including compare-at and primary variant)
        for prod in valid_products:
            for variant in prod.variants:
                authorized_prices.add(round(variant.price, 2))
                if variant.compare_at_price:
                    authorized_prices.add(round(variant.compare_at_price, 2))

        # Add cart numbers
        authorized_prices.add(round(cart.subtotal(), 2))
        authorized_prices.add(round(cart.final_total(), 2))
        authorized_prices.add(round(cart.discount_amount(), 2))
        # Add common line item prices
        for item in cart.items:
            authorized_prices.add(round(item.unit_price, 2))
            authorized_prices.add(round(item.total_price(), 2))

        # Allow $0 or free shipping references if applicable
        authorized_prices.add(0.0)

        for match_str in price_matches:
            val = round(float(match_str), 2)
            # Check if val is within $0.05 of any authorized price
            matched = any(abs(val - auth) <= 0.05 for auth in authorized_prices)
            if not matched:
                logger.error(f"Ungrounded price detected in response: ${val}. Authorized: {authorized_prices}")
                return False, f"Output mentions unauthorized price: ${val}"

        return True, "All output prices verified and grounded."


# Global guardrail engine singleton
guardrail_engine = BrandSafetyGuardrail()
