"""Cross-channel customer state and cart persistence with Redis and in-memory dual mode."""

import json
import time
from typing import Any
import redis.asyncio as aioredis
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import CartItem, CartState

logger = get_logger("redis_store")


class OmniChannelStateStore:
    """Manages cross-channel customer session continuity and cart states."""

    def __init__(self, use_mock: bool | None = None):
        self.use_mock = use_mock if use_mock is not None else settings.USE_MOCK_SERVICES
        self.redis_url = settings.REDIS_URL
        self._redis_client: aioredis.Redis | None = None
        # Thread-safe in-memory state fallback
        self._memory_sessions: dict[str, dict[str, Any]] = {}
        self._abandoned_registry: set[str] = set()

    async def _get_client(self) -> aioredis.Redis | None:
        """Obtain active Redis client if running in live mode."""
        if self.use_mock:
            return None
        if self._redis_client is None:
            try:
                self._redis_client = aioredis.from_url(
                    self.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                )
                await self._redis_client.ping()
            except Exception as e:
                logger.warning(f"Could not connect to Redis at {self.redis_url} ({e}); falling back to memory store")
                self._redis_client = None
        return self._redis_client

    def _customer_key(self, customer_id: str) -> str:
        return f"d2c:customer:{customer_id}:state"

    async def get_customer_state(self, customer_id: str) -> dict[str, Any]:
        """Fetch unified customer session state across channels."""
        client = await self._get_client()
        if client:
            try:
                raw = await client.get(self._customer_key(customer_id))
                if raw:
                    return json.loads(raw)
            except Exception as e:
                logger.error(f"Redis get failed: {e}")

        # In-memory fallback
        if customer_id not in self._memory_sessions:
            self._memory_sessions[customer_id] = {
                "customer_id": customer_id,
                "cart": CartState(cart_id=f"cart_{customer_id}", customer_id=customer_id).model_dump(),
                "conversation_history": [],
                "intent_history": [],
                "customer_tier": "standard",
                "last_active_channel": "web",
                "updated_at": time.time(),
            }
        return self._memory_sessions[customer_id]

    async def save_customer_state(
        self,
        customer_id: str,
        state_data: dict[str, Any],
        ttl_seconds: int = 86400,
    ) -> bool:
        """Persist unified customer session state."""
        state_data["updated_at"] = time.time()
        self._memory_sessions[customer_id] = state_data

        client = await self._get_client()
        if client:
            try:
                serialized = json.dumps(state_data)
                await client.setex(self._customer_key(customer_id), ttl_seconds, serialized)
                return True
            except Exception as e:
                logger.error(f"Redis save failed: {e}")
        return True

    async def get_customer_cart(self, customer_id: str) -> CartState:
        """Retrieve active customer shopping cart."""
        state = await self.get_customer_state(customer_id)
        cart_data = state.get("cart")
        if isinstance(cart_data, dict):
            return CartState.model_validate(cart_data)
        elif isinstance(cart_data, CartState):
            return cart_data
        return CartState(cart_id=f"cart_{customer_id}", customer_id=customer_id)

    async def save_customer_cart(self, customer_id: str, cart: CartState) -> bool:
        """Update and persist shopping cart for a customer."""
        state = await self.get_customer_state(customer_id)
        state["cart"] = cart.model_dump()
        if cart.items:
            self._abandoned_registry.add(customer_id)
        else:
            self._abandoned_registry.discard(customer_id)
        return await self.save_customer_state(customer_id, state)

    async def record_abandoned_cart(self, customer_id: str, cart: CartState) -> bool:
        """Register a cart as active/abandoned pending checkout completion."""
        if cart.items:
            self._abandoned_registry.add(customer_id)
            return True
        return False

    async def clear_abandoned_cart(self, customer_id: str) -> bool:
        """Remove a customer from the abandoned cart registry upon checkout completion."""
        self._abandoned_registry.discard(customer_id)
        return True

    async def list_abandoned_customers(self) -> list[str]:
        """Return all customer IDs with active uncompleted carts."""
        return list(self._abandoned_registry)

    async def append_history(
        self,
        customer_id: str,
        role: str,
        content: str,
        intent: str | None = None,
    ) -> None:
        """Append turn to conversation history."""
        state = await self.get_customer_state(customer_id)
        history: list[dict[str, str]] = state.setdefault("conversation_history", [])
        history.append({"role": role, "content": content})
        if intent:
            intents: list[str] = state.setdefault("intent_history", [])
            intents.append(intent)
        await self.save_customer_state(customer_id, state)


# Global state store singleton
state_store = OmniChannelStateStore()
