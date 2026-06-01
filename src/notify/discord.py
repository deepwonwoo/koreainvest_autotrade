"""Discord 웹훅 알림 + 콘솔 로깅."""
from __future__ import annotations

import logging
import requests

logger = logging.getLogger(__name__)


class Notifier:
    def __init__(self, webhook_url: str = ""):
        self.webhook_url = webhook_url or ""
        self.enabled = bool(self.webhook_url)

    def send(self, msg: str):
        logger.info("[알림] %s", msg.replace("\n", " | "))
        if not self.enabled:
            return
        try:
            requests.post(self.webhook_url, json={"content": msg}, timeout=5)
        except Exception as e:  # noqa: BLE001
            logger.warning("[알림] Discord 전송 실패: %s", e)
