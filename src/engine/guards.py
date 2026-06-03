"""무인 실거래 하드 가드레일 — 순수 함수.
킬스위치 / 장시간 / 시세 sanity / 주문 상한. AI·전략이 못 넘는다.
"""
from __future__ import annotations

from pathlib import Path


def halt_active(state_dir: str = "state") -> bool:
    """state/HALT 파일이 있으면 모든 주문 차단(사용자 즉시 정지 스위치)."""
    return (Path(state_dir) / "HALT").exists()


def is_tradeable_time(now, cfg: dict) -> bool:
    """평일 + 장 시간(기본 09:00~15:20) 안에서만 True."""
    if now.weekday() >= 5:           # 토(5)·일(6)
        return False
    g = cfg.get("guardrails", {})
    t = now.strftime("%H:%M")
    return str(g.get("market_open", "09:00")) <= t <= str(g.get("market_close", "15:20"))


def price_sane(price, change_rate_pct, cfg: dict) -> bool:
    """가격>0 이고 전일대비 변동이 한도(기본 ±31%, KR 가격제한) 이내."""
    if not price or float(price) <= 0:
        return False
    max_dev = float(cfg.get("guardrails", {}).get("price_max_change_pct", 31.0))
    return abs(float(change_rate_pct)) <= max_dev


def order_within_caps(notional: float, equity: float, day_count: int, cfg: dict) -> bool:
    """일일 주문횟수·단건 금액 상한 점검."""
    g = cfg.get("guardrails", {})
    if day_count >= int(g.get("daily_max_orders", 12)):
        return False
    if equity > 0 and notional > float(g.get("max_order_notional_pct", 0.5)) * equity:
        return False
    return True
