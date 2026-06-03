"""
브로커 추상화 — 백테스트/드라이런/실매매가 동일 인터페이스를 쓴다.
PaperBroker(가짜체결) ↔ LiveBroker(실주문) 를 설정 한 줄로 교체.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Holding:
    code: str
    name: str
    qty: int
    avg_price: float
    cur_price: float

    @property
    def value(self) -> float:
        return self.qty * self.cur_price


class Broker:
    """공통 인터페이스."""
    is_live: bool = False

    def get_cash(self) -> float:
        raise NotImplementedError

    def get_holdings(self) -> dict[str, Holding]:
        raise NotImplementedError

    def get_price(self, code: str) -> int:
        raise NotImplementedError

    def buy(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        raise NotImplementedError

    def sell(self, code: str, qty: int, price: int, order_type: str | None = None) -> bool:
        raise NotImplementedError

    def equity(self) -> float:
        return self.get_cash() + sum(h.value for h in self.get_holdings().values())
