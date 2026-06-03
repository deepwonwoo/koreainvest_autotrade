"""
백테스트 엔진 — 비용 반영 일별 포트폴리오 시뮬레이션.

원칙
- 실매매와 **동일한** baseline 함수를 사용: rank_candidates · baseline_target_shares ·
  check_exits · plan_orders. ("검증한 것 = 도는 것")
- **룩어헤드 제거**: 전일(d-1) 신호로 당일(d) 종가에 체결.
- **저회전**: rebalance_days 마다만 리밸런스. 단, 손절·트레일링은 매일 점검,
  레짐 RISK-OFF(0) 전환 시 즉시 전량 청산.
- 비용: 매수 수수료+슬리피지 / 매도 +거래세.
"""
from __future__ import annotations

import logging

import pandas as pd

from src.strategy.trend_swing import compute_signals, rank_candidates
from src.portfolio.sizing import baseline_target_shares
from src.regime.regime import confirmed_regime, exposure_floor_for_level
from src.risk.manager import check_exits
from src.engine.baseline import plan_orders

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
    holdings: dict[str, dict] = {}   # code -> {"qty", "avg_price"}
    peaks: dict[str, float] = {}
    equity_curve, out_dates = [], []
    buy_notional_total = 0.0
    trade_days = 0
    rebal_counter = 0

    for i, d in enumerate(sim_dates):
        row = close_df.loc[d]
        prices = {c: float(row[c]) for c in close_df.columns if pd.notna(row[c]) and row[c] > 0}
        equity = cash + sum(prices.get(c, 0.0) * h["qty"] for c, h in holdings.items())

        dprev = sim_dates[i - 1] if i >= 1 else d  # 전일 신호(룩어헤드 방지)
        exposure = exposure_floor_for_level(int(reg.loc[dprev]), cfg) if use_regime else fixed_exposure

        # 매일: 손절·트레일링
        force_sell = check_exits(holdings, prices, cfg, peaks)

        do_rebal = (i == 0) or (rebal_counter % rebal_every == 0)
        rebal_counter += 1
        force_liquidate = use_regime and exposure <= 0 and bool(holdings)

        holdings_qty = {c: h["qty"] for c, h in holdings.items()}
        if force_liquidate:
            target_shares: dict[str, int] = {}
            do_rebal = True
        elif do_rebal and exposure > 0:
            ranked = rank_candidates(elig_df.loc[dprev], score_df.loc[dprev])
            target_shares = baseline_target_shares(ranked, prices, exposure, equity, cfg)
        else:
            target_shares = holdings_qty  # 비리밸런스일: 보유 유지(손절만 반영)

        if do_rebal or force_sell:
            orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
            cash, traded, buy_notional = _apply_orders(holdings, orders, prices, cash,
                                                       buy_cost, sell_cost)
            buy_notional_total += buy_notional
            if traded:
                trade_days += 1

        equity_after = cash + sum(prices.get(c, 0.0) * h["qty"] for c, h in holdings.items())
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


def _apply_orders(holdings: dict, orders: list, prices: dict, cash: float,
                  buy_cost: float, sell_cost: float):
    """주문 리스트를 holdings/cash 에 반영(비용 차감). 매도 먼저(현금 확보)."""
    traded = False
    buy_notional = 0.0
    for side, code, qty in orders:
        if side != "SELL":
            continue
        p = prices.get(code)
        if not p:
            continue
        cash += p * qty * (1 - sell_cost)
        h = holdings.get(code)
        if h:
            h["qty"] -= qty
            if h["qty"] <= 0:
                del holdings[code]
        traded = True
    for side, code, qty in orders:
        if side != "BUY":
            continue
        p = prices.get(code)
        if not p:
            continue
        cost_per = p * (1 + buy_cost)
        afford = min(qty, int(cash // cost_per))
        if afford <= 0:
            continue
        cash -= p * afford * (1 + buy_cost)
        h = holdings.get(code, {"qty": 0, "avg_price": 0.0})
        new_qty = h["qty"] + afford
        h["avg_price"] = (h["avg_price"] * h["qty"] + p * afford) / new_qty
        h["qty"] = new_qty
        holdings[code] = h
        buy_notional += p * afford
        traded = True
    return cash, traded, buy_notional


def buy_and_hold(code: str, panel: dict[str, pd.DataFrame], cfg: dict) -> pd.Series:
    bt = cfg.get("backtest", {})
    init = float(bt.get("initial_capital", 10_000_000))
    if code not in panel:
        return pd.Series(dtype=float)
    s = panel[code].set_index("date")["close"].astype(float)
    return init * (s / s.iloc[0])
