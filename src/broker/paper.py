"""
PaperBroker — 실시세로 가짜체결. 실주문 0.
계좌 상태(현금·보유)는 state/paper_account.json 에 영속.
실시세 조회는 KIS 클라이언트(읽기 전용) 사용.
"""
from __future__ import annotations

import logging

from .base import Broker, Holding
from src.utils import state

logger = logging.getLogger(__name__)


class PaperBroker(Broker):
    is_live = False

    def __init__(self, client, initial_cash: float = 1_000_000,
                 buy_cost: float = 0.00115, sell_cost: float = 0.00265):
        self.client = client
        self.buy_cost = buy_cost     # 수수료+슬리피지(편도)
        self.sell_cost = sell_cost   # +거래세
        acc = state.load_json("paper_account.json", {})
        if not acc:
            acc = {"cash": initial_cash, "holdings": {}}
            state.save_json("paper_account.json", acc)
            logger.info("[PAPER] 새 가짜계좌 생성: 현금 %s원", f"{initial_cash:,.0f}")
        self._acc = acc

    def _save(self):
        state.save_json("paper_account.json", self._acc)

    def get_cash(self) -> float:
        return float(self._acc["cash"])

    def get_price(self, code: str) -> int:
        return self.client.get_current_price(code)["price"]

    def get_holdings(self) -> dict[str, Holding]:
        out = {}
        for code, h in self._acc["holdings"].items():
            cur = self.get_price(code)
            out[code] = Holding(code, h.get("name", code), int(h["qty"]),
                                float(h["avg_price"]), float(cur))
        return out

    def buy(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        cost = price * qty * (1 + self.buy_cost)
        if qty <= 0 or cost > self._acc["cash"]:
            logger.warning("[PAPER] 매수불가 %s %d주 (현금부족)", code, qty)
            return False
        h = self._acc["holdings"].get(code, {"qty": 0, "avg_price": 0, "name": code})
        new_qty = h["qty"] + qty
        h["avg_price"] = (h["avg_price"] * h["qty"] + price * qty) / new_qty
        h["qty"] = new_qty
        try:
            h["name"] = self.client.get_current_price(code).get("name", code)
        except Exception:
            pass
        self._acc["holdings"][code] = h
        self._acc["cash"] -= cost
        self._save()
        logger.info("[PAPER 매수] %s %d주 @%s (비용반영 %s)", code, qty, f"{price:,}", f"{cost:,.0f}")
        return True

    def sell(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        h = self._acc["holdings"].get(code)
        if not h or qty <= 0 or qty > h["qty"]:
            logger.warning("[PAPER] 매도불가 %s %d주", code, qty)
            return False
        proceeds = price * qty * (1 - self.sell_cost)
        h["qty"] -= qty
        if h["qty"] == 0:
            del self._acc["holdings"][code]
        else:
            self._acc["holdings"][code] = h
        self._acc["cash"] += proceeds
        self._save()
        logger.info("[PAPER 매도] %s %d주 @%s (수령 %s)", code, qty, f"{price:,}", f"{proceeds:,.0f}")
        return True
