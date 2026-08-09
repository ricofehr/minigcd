"""Pub/Sub push delivery over HTTP."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("minis3ns.pubsub.push")

PUSH_TIMEOUT_SECONDS = 10.0


class HttpxPushDelivery:
    async def deliver(self, endpoint: str, payload: dict[str, Any]) -> bool:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=PUSH_TIMEOUT_SECONDS) as client:
                response = await client.post(endpoint, json=payload)
        except httpx.HTTPError as error:
            logger.warning("push delivery to %s failed: %s", endpoint, error)
            return False
        return 200 <= response.status_code < 300
