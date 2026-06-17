# src/strategy/base.py
"""전략 플러그인 인터페이스 — 느린/액티브 전략을 같은 파이프라인에 끼운다.

Strategy 는 universe() 와 propose_targets() 만 책임진다(무엇을 살지).
손절·서킷·가드레일·집행은 공통 파이프라인(run_sleeve)이 담당한다(어떻게 안전하게).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class StrategyContext:
    panel: dict             # {code: 일봉 DataFrame}
    index_close: pd.Series  # 레짐 프록시 종가
    prices: dict            # {code: 현재가}
    holdings_qty: dict      # {code: 보유주수}
    equity: float
    cfg: dict               # effective_cfg 적용된 설정
    decision: dict | None   # AI decision.json (신선분)
    today: str
    meta: dict = field(default_factory=dict)  # 전략이 진단치(레짐/노출)를 되돌려주는 통로


class Strategy:
    """전략 베이스. 하위 클래스가 universe/propose_targets 를 구현."""
    name: str = "base"

    def universe(self, cfg: dict) -> list[str]:
        raise NotImplementedError

    def effective_cfg(self, cfg: dict) -> dict:
        """전략별 파라미터(MA·트레일링 등)를 cfg 에 주입한 사본 반환. 기본=무변경."""
        return cfg

    def propose_targets(self, ctx: StrategyContext) -> dict[str, int]:
        """목표 보유 주수 {code: qty} 반환."""
        raise NotImplementedError


_REGISTRY: dict[str, "Strategy"] = {}


def register(strategy: "Strategy") -> None:
    _REGISTRY[strategy.name] = strategy


def get_strategy(name: str) -> "Strategy":
    if name not in _REGISTRY:
        raise KeyError(f"unknown strategy: {name!r} (registered: {sorted(_REGISTRY)})")
    return _REGISTRY[name]
