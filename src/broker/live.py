"""
LiveBroker — 실제 KIS 주문. KISClient.enable_orders=True 일 때만 동작.
실거래 단계에서만 사용. 기본은 PaperBroker.
"""
from __future__ import annotations

import logging

from .base import Broker, Holding

logger = logging.getLogger(__name__)


class LiveBroker(Broker):
    is_live = True

    def __init__(self, client, order_type: str = "limit", limit_offset_ticks: int = 1):
        if not client.enable_orders:
            raise PermissionError("LiveBroker는 enable_orders=True 필요(실거래 단계에서만).")
        self.client = client
        self.order_type = order_type
        self.limit_offset_ticks = limit_offset_ticks

    def get_cash(self) -> float:
        return float(self.client.get_cash())

    def equity(self) -> float:
        """평가액은 계좌 총평가금액(미정산 매도대금 포함). 주문가능현금으로
        계산하면 T+2 미정산 매도대금이 빠져 매도 후 평가액이 과소계상됨."""
        return float(self.client.get_balance_summary()["total_eval"])

    def get_price(self, code: str) -> int:
        return self.client.get_current_price(code)["price"]

    def get_holdings(self) -> dict[str, Holding]:
        out = {}
        for code, h in self.client.get_holdings().items():
            out[code] = Holding(code, h["name"], h["qty"], h["avg_price"], h["cur_price"])
        return out

    def buy(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        try:
            self.client.buy(code, qty, price, order_type or self.order_type)
            return True
        except Exception as e:  # noqa: BLE001
            logger.error("[LIVE 매수 실패] %s %d주: %s", code, qty, e)
            return False

    def sell(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        try:
            self.client.sell(code, qty, price, order_type or self.order_type)
            return True
        except Exception as e:  # noqa: BLE001
            logger.error("[LIVE 매도 실패] %s %d주: %s", code, qty, e)
            return False
