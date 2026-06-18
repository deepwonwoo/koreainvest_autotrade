# src/engine/sleeve.py
"""모의(paper) 슬리브 러너 — 전략 플러그인 + 공통 하드룰 파이프라인.

run_once(실돈)는 건드리지 않는다(불변식 #2). 이 러너는 PaperBroker 만 쓰므로
구조적으로 실주문이 불가능하다(불변식 #4). 손절·서킷·가드레일·시세sanity 는
trader._guarded_execute / risk / check_exits 를 그대로 재사용해 모든 슬리브에 적용한다.
"""
from __future__ import annotations

import datetime as dt
import logging

from src.kis.client import KISClient
from src.broker.paper import PaperBroker
from src.strategy.base import StrategyContext, get_strategy
import src.strategy.active_swing  # noqa: F401  (전략 등록)
from src.engine.trader import _quotes, _guarded_execute, _snapshot
from src.engine.baseline import plan_orders
from src.data.history import build_price_panel
from src.risk import manager as risk
from src.risk.manager import check_exits
from src.agent import schema
from src.notify.discord import Notifier
from src.utils import state
from src.utils.logger import Journal

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def load_sleeves(cfg: dict) -> list[dict]:
    return list(cfg.get("paper_sleeves", []))


def run_sleeve(cfg: dict, sleeve: dict) -> dict:
    name = sleeve["name"]
    strat = get_strategy(sleeve["strategy"])
    eff = strat.effective_cfg(cfg)
    eff["secrets"] = cfg.get("secrets", {})

    costs = cfg.get("costs", {})
    buy_cost = float(costs.get("commission", 0.00015)) + float(costs.get("slippage", 0.001))
    sell_cost = buy_cost + float(costs.get("tax_sell", 0.0015))

    client = KISClient(cfg["secrets"], enable_orders=False)   # paper: 주문 절대 불가
    state.set_scope(f"paper/{name}")
    broker = PaperBroker(client, initial_cash=float(sleeve.get("capital", 1_000_000)),
                         buy_cost=buy_cost, sell_cost=sell_cost)
    journal = Journal(journal_dir=f"journal/paper/{name}")
    label = f"PAPER:{name}"

    holdings = broker.get_holdings()
    equity = broker.equity()
    rk = risk.evaluate(equity, eff)

    end = dt.datetime.now(KST).strftime("%Y%m%d")
    start = (dt.datetime.now(KST) - dt.timedelta(days=400)).strftime("%Y%m%d")
    proxy = eff["strategy"].get("etf_code", "069500")
    uni = strat.universe(eff)
    panel = build_price_panel(client, list(dict.fromkeys(uni + [proxy])), start, end)
    if proxy not in panel:
        raise RuntimeError(f"[{name}] 지수 프록시 {proxy} 데이터 없음")
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in uni if c in panel}

    quotes = _quotes(client, list(holdings) + uni)
    prices = {c: q["price"] for c, q in quotes.items()}

    decision = schema.load_decision(float(eff.get("ops", {}).get("decision_max_age_hours", 12)))
    holdings_qty = {c: h.qty for c, h in holdings.items()}
    ctx = StrategyContext(panel=panel_trade, index_close=index_close, prices=prices,
                          holdings_qty=holdings_qty, equity=equity, cfg=eff,
                          decision=decision, today=state.today_str())
    target_shares = strat.propose_targets(ctx)

    peaks = state.load_json("peaks.json", {})
    hold_exit = {c: {"avg_price": h.avg_price, "qty": h.qty} for c, h in holdings.items()}
    force_sell = check_exits(hold_exit, prices, eff, peaks)
    state.save_json("peaks.json", {c: peaks[c] for c in holdings if c in peaks})
    if rk["force_liquidate"]:
        target_shares, force_sell = {}, {c: "리스크청산" for c in holdings}

    band = float(eff.get("strategy", {}).get("no_trade_band", 0.05))
    orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
    if rk["block_buys"]:
        orders = [o for o in orders if o[0] == "SELL"]

    name_map = {u["code"]: u["name"] for u in cfg.get("universe", [])}
    name_map.update({c: h.name for c, h in holdings.items()})
    trades, skipped = _guarded_execute(broker, eff, orders, quotes, equity, label, journal,
                                       name_map, f"{name} 액티브", force_sell, buy_cost)

    snap = _snapshot(label, ctx.meta.get("regime_level", -1),
                     ctx.meta.get("exposure", 0.0), broker, name_map, rk,
                     f"{name} 액티브 스윙", trades)
    snap["sleeve"] = name
    snap["orders_planned"] = [list(o) for o in orders]
    snap["skipped"] = skipped
    snap["final_targets"] = target_shares
    state.save_json("positions.json", snap)
    journal.daily(snap)
    Notifier(cfg["secrets"].get("DISCORD_WEBHOOK_URL", "")).send(
        f"📄 [{label}] 평가 {snap['equity']:,.0f}원 · 주문 {len(trades)}건")
    return snap
