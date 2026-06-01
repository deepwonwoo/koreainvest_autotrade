"""
백테스트 엔진 — 비용 반영 일별 포트폴리오 시뮬레이션.

원칙
- 전략(trend_swing)·레짐(regime) 신호 함수를 실매매와 동일하게 사용.
- **룩어헤드 제거**: 전일(d-1) 신호로 당일(d) 종가에 체결.
- **저회전**: N거래일마다만 리밸런스. 단, 레짐이 RISK-OFF(0)로 떨어지면
  당일 즉시 전량 청산(하락장 빠른 회피 = 손실 방어의 핵심).
- 비용: 매수 수수료+슬리피지 / 매도 +거래세.
"""
from __future__ import annotations

import logging

import pandas as pd

from src.strategy.trend_swing import compute_signals, select_targets
from src.regime.regime import confirmed_regime, exposure_for_level

logger = logging.getLogger(__name__)


def run_backtest(panel: dict[str, pd.DataFrame], index_close: pd.Series, cfg: dict,
                 *, use_regime: bool = True, fixed_exposure: float = 0.95) -> dict:
    bt = cfg.get("backtest", {})
    costs = cfg.get("costs", {})
    scfg = cfg.get("strategy", {})
    init_cap = float(bt.get("initial_capital", 10_000_000))
    buy_cost = float(costs.get("commission", 0.00015)) + float(costs.get("slippage", 0.001))
    sell_cost = buy_cost + float(costs.get("tax_sell", 0.0015))
    rebal_every = int(scfg.get("rebalance_days", 10))
    band = float(scfg.get("no_trade_band", 0.05))

    close_df, elig_df, score_df = compute_signals(panel, cfg)
    idx = close_df.index
    reg = confirmed_regime(index_close.reindex(idx).ffill(), cfg)

    warmup = int(cfg.get("regime", {}).get("index_ma_long", 200))
    valid = index_close.reindex(idx).ffill().rolling(warmup).mean().notna()
    sim_dates = [d for d in idx if valid.get(d, False)]
    if len(sim_dates) < 2:
        return {"error": "워밍업 데이터 부족"}

    cash = init_cap
    holdings: dict[str, int] = {}
    equity_curve, out_dates = [], []
    buy_notional_total = 0.0
    trade_days = 0
    rebal_counter = 0

    def price_on(prices, c):
        v = prices.get(c)
        return float(v) if pd.notna(v) else None

    for i, d in enumerate(sim_dates):
        prices = close_df.loc[d]
        equity = cash + sum((price_on(prices, c) or 0) * q for c, q in holdings.items())

        dprev = sim_dates[i - 1] if i >= 1 else d  # 전일 신호(룩어헤드 방지)
        if use_regime:
            exposure = exposure_for_level(int(reg.loc[dprev]), cfg)
        else:
            exposure = fixed_exposure

        # 리밸런스 시점인지
        do_rebal = (i == 0) or (rebal_counter % rebal_every == 0)
        rebal_counter += 1

        # RISK-OFF면 즉시 전량 청산(매일 체크)
        force_liquidate = use_regime and exposure <= 0 and holdings

        targets: dict[str, float] = {}
        if force_liquidate:
            targets = {}
            do_rebal = True
        elif do_rebal and exposure > 0:
            targets = select_targets(dprev, elig_df.loc[dprev], score_df.loc[dprev],
                                     exposure, cfg)

        if do_rebal:
            traded = _rebalance(holdings, targets, prices, equity, band,
                                buy_cost, sell_cost, price_on,
                                cash_ref := [cash])
            cash = cash_ref[0]
            buy_notional_total += traded["buy_notional"]
            if traded["traded"]:
                trade_days += 1

        equity_after = cash + sum((price_on(prices, c) or 0) * q for c, q in holdings.items())
        equity_curve.append(equity_after)
        out_dates.append(d)

    equity = pd.Series(equity_curve, index=out_dates)
    avg_equity = equity.mean()
    return {
        "equity": equity,
        "regime": reg,
        "trade_days": trade_days,
        "turnover_x": buy_notional_total / avg_equity if avg_equity else 0,
        "final_cash": cash,
        "n_dates": len(sim_dates),
    }


def _rebalance(holdings, targets, prices, equity, band, buy_cost, sell_cost,
               price_on, cash_ref) -> dict:
    """holdings 를 targets(비중)로 이동. cash_ref=[cash] in/out."""
    cash = cash_ref[0]
    traded = False
    buy_notional = 0.0

    target_shares: dict[str, int] = {}
    for c, w in targets.items():
        p = price_on(prices, c)
        if p and p > 0:
            target_shares[c] = int((w * equity) // p)

    # 1) 매도/축소
    for c, q in list(holdings.items()):
        p = price_on(prices, c)
        if p is None:
            continue
        tgt = target_shares.get(c, 0)
        if tgt > 0 and equity > 0:
            if abs((p * tgt - p * q) / equity) < band:
                continue
        if tgt < q:
            cash += p * (q - tgt) * (1 - sell_cost)
            if tgt == 0:
                del holdings[c]
            else:
                holdings[c] = tgt
            traded = True

    # 2) 매수/증대
    for c, tgt in target_shares.items():
        p = price_on(prices, c)
        if p is None or tgt <= 0:
            continue
        cur = holdings.get(c, 0)
        if tgt <= cur:
            continue
        if cur > 0 and equity > 0 and abs((p * tgt - p * cur) / equity) < band:
            continue
        cost_per = p * (1 + buy_cost)
        buy_q = min(tgt - cur, int(cash // cost_per))
        if buy_q <= 0:
            continue
        cash -= p * buy_q * (1 + buy_cost)
        holdings[c] = cur + buy_q
        buy_notional += p * buy_q
        traded = True

    cash_ref[0] = cash
    return {"traded": traded, "buy_notional": buy_notional}


def buy_and_hold(code: str, panel: dict[str, pd.DataFrame], cfg: dict) -> pd.Series:
    bt = cfg.get("backtest", {})
    init = float(bt.get("initial_capital", 10_000_000))
    if code not in panel:
        return pd.Series(dtype=float)
    s = panel[code].set_index("date")["close"].astype(float)
    return init * (s / s.iloc[0])
