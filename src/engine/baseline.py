"""baseline 의사결정 순수 함수 — 백테스트·실매매 공통.
외부 API 의존 없음(데이터는 인자로 받음) → 단위테스트 용이.
"""
from __future__ import annotations

import pandas as pd

from src.strategy.trend_swing import compute_signals, rank_candidates
from src.regime.regime import confirmed_regime, exposure_floor_for_level


def build_baseline(panel: dict, index_close: pd.Series, cfg: dict) -> dict:
    """최신 시점 baseline: {level, exposure(floor), ranked[codes], reason}."""
    close_df, elig_df, score_df = compute_signals(panel, cfg)
    idx = close_df.index
    reg = confirmed_regime(index_close.reindex(idx).ffill(), cfg)
    last = idx[-1]
    level = int(reg.loc[last])
    exposure = exposure_floor_for_level(level, cfg)
    ranked = (rank_candidates(elig_df.loc[last], score_df.loc[last])
              if exposure > 0 else [])
    scores = {c: float(score_df.loc[last][c]) for c in ranked}
    reason = f"레짐 레벨 {level}, 적격후보 {len(ranked)}종, baseline노출 {exposure:.0%}"
    return {"level": level, "exposure": exposure, "ranked": ranked,
            "scores": scores, "reason": reason}


def plan_orders(holdings: dict, target_shares: dict, prices: dict,
                equity: float, band: float, force_sell: dict | None = None) -> list:
    """보유→목표 차이를 (side, code, qty) 리스트로. force_sell은 전량 청산."""
    force_sell = force_sell or {}
    orders = []
    for code, qty in holdings.items():
        if code in force_sell:
            orders.append(("SELL", code, qty))
            continue
        tgt = target_shares.get(code, 0)
        if tgt < qty:
            p = prices.get(code, 0)
            if tgt > 0 and equity > 0 and p > 0 and abs(p * (tgt - qty) / equity) < band:
                continue
            orders.append(("SELL", code, qty - tgt))
    for code, tgt in target_shares.items():
        if code in force_sell:
            continue
        cur = holdings.get(code, 0)
        if tgt <= cur:
            continue
        p = prices.get(code, 0)
        if cur > 0 and equity > 0 and p > 0 and abs(p * (tgt - cur) / equity) < band:
            continue
        orders.append(("BUY", code, tgt - cur))
    return orders
