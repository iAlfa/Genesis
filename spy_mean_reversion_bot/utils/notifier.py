"""Webhook alert dispatcher for Discord and HTTP-compatible alert receivers."""

from __future__ import annotations

import datetime
import json
import logging
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger("spy_bot.notifier")


class WebhookNotifier:
    """Dispatches formatted notifications to Discord or HTTP webhook endpoints."""

    def __init__(self, webhook_url: Optional[str] = None):
        self.webhook_url = webhook_url.strip() if webhook_url else None

    def send_alert(
        self,
        message: str,
        level: str = "INFO",
        title: Optional[str] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Send an alert via webhook.

        Args:
            message: Core alert message text.
            level: Severity tag ('INFO', 'WARNING', 'CRITICAL').
            title: Optional headline/title for the alert embed.
            extra_fields: Key-value metadata dictionary to include in the payload.

        Returns:
            bool: True if alert was delivered successfully, False otherwise.
        """
        if not self.webhook_url:
            logger.debug("No webhook URL configured. Alert suppressed: [%s] %s", level, message)
            return False

        color_map = {
            "INFO": 0x3498DB,      # Blue
            "WARNING": 0xF39C12,   # Amber
            "CRITICAL": 0xE74C3C,  # Red
        }
        color = color_map.get(level.upper(), 0x95A5A6)
        timestamp_str = datetime.datetime.now(datetime.timezone.utc).isoformat()

        # Build Discord webhook payload with rich embed
        embed: Dict[str, Any] = {
            "title": title or f"SPY Bot Alert: {level.upper()}",
            "description": message,
            "color": color,
            "timestamp": timestamp_str,
            "footer": {"text": "SPY Mean Reversion Bot (Alpaca Paper)"},
        }

        if extra_fields:
            fields = []
            for key, val in extra_fields.items():
                fields.append({
                    "name": str(key),
                    "value": str(val),
                    "inline": True,
                })
            embed["fields"] = fields

        payload = {
            "content": f"**[{level.upper()}]** {message}" if level.upper() == "CRITICAL" else None,
            "embeds": [embed],
        }

        try:
            response = requests.post(
                self.webhook_url,
                data=json.dumps(payload),
                headers={"Content-Type": "application/json"},
                timeout=5.0,
            )
            if response.status_code in (200, 204):
                logger.debug("Webhook alert delivered successfully.")
                return True
            else:
                logger.warning(
                    "Webhook request rejected with status %d: %s",
                    response.status_code,
                    response.text,
                )
                return False
        except Exception as exc:
            logger.warning("Failed to dispatch webhook alert: %s", exc)
            return False
