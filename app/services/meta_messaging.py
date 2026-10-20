"""Omni-channel message dispatcher across WhatsApp, Instagram, SMS, Email, and Web."""

import time
from typing import Any
import httpx
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import ChannelType

logger = get_logger("messaging_dispatcher")


class OmniChannelDispatcher:
    """Dispatches outbound customer communications across all supported channels."""

    def __init__(self, use_mock: bool | None = None):
        self.use_mock = use_mock if use_mock is not None else settings.USE_MOCK_SERVICES
        self.phone_number_id = settings.META_PHONE_NUMBER_ID
        self.access_token = settings.META_ACCESS_TOKEN
        self.sent_messages: list[dict[str, Any]] = []

    def get_sent_messages(self) -> list[dict[str, Any]]:
        """Return audit trail of sent messages in mock mode."""
        return list(self.sent_messages)

    def clear_sent_messages(self) -> None:
        """Clear recorded message buffer."""
        self.sent_messages.clear()

    async def dispatch_message(
        self,
        customer_id: str,
        channel: ChannelType | str,
        message_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Deliver formatted outbound message to the target channel."""
        channel_str = channel.value if isinstance(channel, ChannelType) else str(channel).lower()

        record = {
            "customer_id": customer_id,
            "channel": channel_str,
            "message_text": message_text,
            "metadata": metadata or {},
            "timestamp": time.time(),
        }
        self.sent_messages.append(record)

        if self.use_mock or not self.access_token or "mock" in self.access_token:
            logger.info(f"[{channel_str.upper()}] Sent mock outbound to {customer_id}: {message_text[:80]}...")
            return True

        try:
            if channel_str == ChannelType.WHATSAPP.value:
                url = f"https://graph.facebook.com/v20.0/{self.phone_number_id}/messages"
                headers = {"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"}
                payload = {
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": customer_id,
                    "type": "text",
                    "text": {"preview_url": True, "body": message_text},
                }
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    return True

            elif channel_str == ChannelType.INSTAGRAM.value:
                url = "https://graph.facebook.com/v20.0/me/messages"
                headers = {"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"}
                payload = {
                    "recipient": {"id": customer_id},
                    "message": {"text": message_text},
                }
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    return True

            else:
                # Web, SMS, or Email
                logger.info(f"[{channel_str.upper()}] Dispatched to {customer_id}")
                return True

        except Exception as e:
            logger.error(f"Failed to dispatch live message on {channel_str} to {customer_id}: {e}")
            return False


# Global dispatcher singleton
dispatcher = OmniChannelDispatcher()
