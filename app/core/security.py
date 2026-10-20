"""Deterministic webhook signature verification for Meta and Shopify."""

import base64
import hashlib
import hmac


def verify_meta_signature(
    payload_body: bytes,
    signature_header: str | None,
    app_secret: str,
) -> bool:
    """Verify Meta (WhatsApp/Instagram) webhook X-Hub-Signature-256.

    Expected format: sha256=<hex_digest>
    """
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    received_hash = signature_header[7:].strip()
    expected_hash = hmac.new(
        key=app_secret.encode("utf-8"),
        msg=payload_body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_hash, received_hash)


def verify_shopify_signature(
    payload_body: bytes,
    hmac_header: str | None,
    webhook_secret: str,
) -> bool:
    """Verify Shopify webhook X-Shopify-Hmac-Sha256.

    Expected format: base64-encoded HMAC-SHA256 digest
    """
    if not hmac_header:
        return False

    calculated_hmac = base64.b64encode(
        hmac.new(
            key=webhook_secret.encode("utf-8"),
            msg=payload_body,
            digestmod=hashlib.sha256,
        ).digest()
    ).decode("utf-8")

    return hmac.compare_digest(calculated_hmac, hmac_header.strip())
