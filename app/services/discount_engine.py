"""Deterministic discount engine enforcing mathematical gross-margin floor guardrails."""

import math
from typing import Any
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import CartState

logger = get_logger("discount_engine")


class DiscountEngine:
    """Computes and validates discounts under strict margin protection constraints."""

    def __init__(self):
        self.margin_floor: float = settings.MIN_GROSS_MARGIN_FLOOR  # 0.45 (45%)
        self.max_discount_cap: float = settings.MAX_DISCOUNT_CAP    # 0.25 (25%)
        self.tier_caps: dict[str, float] = {
            "standard": 0.10,
            "repeat": 0.15,
            "vip": 0.20,
        }
        self.known_promos: dict[str, float] = {
            "WELCOME10": 0.10,
            "SAVE10": 0.10,
            "VIP15": 0.15,
            "BUNDLE20": 0.20,
            "FLASH25": 0.25,
        }

    def compute_max_safe_discount(self, subtotal: float, total_cogs: float) -> float:
        """Compute the maximum allowable discount fraction that preserves the margin floor.

        Constraint: (Subtotal * (1 - D) - Total_COGS) / (Subtotal * (1 - D)) >= Margin_Floor
        => 1 - Total_COGS / (Subtotal * (1 - D)) >= Margin_Floor
        => 1 - Margin_Floor >= Total_COGS / (Subtotal * (1 - D))
        => (1 - D) >= Total_COGS / (Subtotal * (1 - Margin_Floor))
        => D <= 1 - Total_COGS / (Subtotal * (1 - Margin_Floor))
        """
        if subtotal <= 0.0 or total_cogs <= 0.0:
            return 0.0

        if self.margin_floor >= 1.0:
            return 0.0

        raw_margin = (subtotal - total_cogs) / subtotal
        if raw_margin <= self.margin_floor:
            return 0.0

        # Exact formula for maintaining margin >= margin_floor:
        max_d = 1.0 - (total_cogs / (subtotal * (1.0 - self.margin_floor)))
        # Margin safe discount cannot exceed the gap between raw margin and margin floor
        safe_gap = max(0.0, raw_margin - self.margin_floor)
        return max(0.0, min(max_d, safe_gap, self.max_discount_cap))

    def calculate_margin_safe_discount(
        self,
        cart: CartState,
        customer_tier: str = "standard",
        is_price_objection: bool = False,
        is_abandoned_cart: bool = False,
    ) -> tuple[float, str | None]:
        """Calculate the optimal margin-safe discount percentage and generate code.

        Returns: (discount_pct, discount_code)
        """
        subtotal = cart.subtotal()
        total_cogs = cart.total_cogs()

        if subtotal <= 0.0:
            return 0.0, None

        max_safe_d = self.compute_max_safe_discount(subtotal, total_cogs)
        tier_cap = self.tier_caps.get(customer_tier.lower(), 0.10)

        # Allow up to max_discount_cap if it's a high-value multi-item cart
        effective_cap = min(tier_cap, self.max_discount_cap)
        if len(cart.items) >= 3 and is_price_objection:
            effective_cap = min(effective_cap + 0.05, self.max_discount_cap)

        target_discount = min(effective_cap, max_safe_d)

        # Floor to the nearest 5% increment (e.g. 0.05, 0.10, 0.15, 0.20)
        stepped_discount = math.floor(target_discount * 20.0) / 20.0

        if stepped_discount < 0.05:
            logger.info(f"Margin constraint prevented discount: subtotal={subtotal}, cogs={total_cogs}")
            return 0.0, None

        stepped_pct_int = int(round(stepped_discount * 100))

        # Generate deterministic coupon code
        if is_abandoned_cart:
            code = f"HELIO-RECOVERY{stepped_pct_int}"
        elif customer_tier.lower() == "vip":
            code = f"HELIO-VIP{stepped_pct_int}"
        else:
            code = f"HELIO-SAVE{stepped_pct_int}"

        return stepped_discount, code

    def validate_coupon_code(self, cart: CartState, coupon_code: str) -> tuple[bool, float, str]:
        """Validate whether a customer-entered discount code exists and preserves margin.

        Returns: (is_valid, discount_pct, explanation_message)
        """
        clean_code = coupon_code.strip().upper()
        subtotal = cart.subtotal()
        total_cogs = cart.total_cogs()

        if subtotal <= 0.0:
            return False, 0.0, "Cart is currently empty."

        discount_pct = self.known_promos.get(clean_code)

        # Also support generated codes like HELIO-SAVE10, HELIO-VIP15, HELIO-RECOVERY10
        if discount_pct is None:
            if clean_code.startswith("HELIO-SAVE") or clean_code.startswith("HELIO-VIP") or clean_code.startswith("HELIO-RECOVERY"):
                try:
                    num_part = "".join(filter(str.isdigit, clean_code))
                    if num_part:
                        discount_pct = int(num_part) / 100.0
                except ValueError:
                    discount_pct = None

        if discount_pct is None:
            return False, 0.0, f"Promo code '{clean_code}' is invalid or expired."

        max_safe_d = self.compute_max_safe_discount(subtotal, total_cogs)

        if discount_pct > max_safe_d:
            logger.warning(
                f"Coupon {clean_code} ({discount_pct*100}%) exceeds safe margin discount ({max_safe_d*100:.1f}%)"
            )
            return (
                False,
                0.0,
                f"Coupon '{clean_code}' cannot be applied because it violates the minimum order margin threshold.",
            )

        return True, discount_pct, f"Coupon '{clean_code}' applied successfully! ({int(discount_pct*100)}% off)"

    def apply_discount_to_cart(self, cart: CartState, discount_pct: float, code: str) -> CartState:
        """Apply a validated discount to the cart and update fields."""
        cart.applied_discount_code = code
        cart.discount_pct = discount_pct
        return cart


# Global discount engine singleton
discount_engine = DiscountEngine()
