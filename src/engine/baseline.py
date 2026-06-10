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


def should_rebalance(rebal: dict, today: str, every: int) -> tuple[bool, dict]:
    """리밸런스 게이팅 — 백테스트의 rebal_counter와 동일 의미(거래일 1회 카운트).
    반환 (do_rebal, 갱신된 상태). 실행 완료 후 호출측이 last_date/runs_since 리셋."""
    r = dict(rebal)
    if r.get("counted_date") != today:           # 하루 1회만 카운트
        r["runs_since"] = int(r.get("runs_since", 0)) + 1
        r["counted_date"] = today
    first = "last_date" not in r
    do = first or int(r.get("runs_since", 0)) >= int(every)
    return do, r


def derisk_shares(holdings_qty: dict, prices: dict, equity: float,
                  target_exposure: float, band: float = 0.05) -> dict:
    """보유를 target_exposure까지 '비례 축소'한 목표 주수(매도 전용).
    target ≥ 현재노출-band 면 그대로(매수·미세매도 없음). 리밸런스일 사이의
    AI/레짐 하향 방어에 사용 — 검증된 baseline을 건드리지 않는 sell-only."""
    if equity <= 0 or not holdings_qty:
        return dict(holdings_qty)
    cur_val = sum(prices.get(c, 0) * q for c, q in holdings_qty.items())
    cur_exp = cur_val / equity
    if cur_exp <= 0 or target_exposure >= cur_exp - band:
        return dict(holdings_qty)
    factor = max(0.0, float(target_exposure) / cur_exp)
    # 반올림(내림 아님): 1~2주 소액 보유에서 int() 내림은 비례축소를 전량청산으로 만듦
    return {c: int(q * factor + 0.5) for c, q in holdings_qty.items()}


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
