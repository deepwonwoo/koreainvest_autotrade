"""
트레이더 — 1회 점검·체결 패스(run_once).

하루 한 번 실행하면: 평가→리스크체크→오늘 baseline 목표→손절/리밸런스 주문→기록.
백테스트와 동일한 build_baseline·size_positions·check_exits·plan_orders 를 써서
"검증한 것 = 도는 것"을 보장. v1의 종일 루프 없이 멱등적 단발 실행.
"""
from __future__ import annotations

import logging

from src.kis.client import KISClient
from src.broker.paper import PaperBroker
from src.broker.live import LiveBroker
from src.engine import planner
from src.engine.baseline import plan_orders
from src.portfolio.sizing import baseline_target_shares
from src.risk import manager as risk
from src.risk.manager import check_exits
from src.notify.discord import Notifier
from src.utils import state
from src.utils.logger import Journal

logger = logging.getLogger(__name__)


def run_once(cfg: dict, *, live: bool = False, enable_orders: bool = False) -> dict:
    secrets = cfg["secrets"]
    costs = cfg.get("costs", {})
    buy_cost = float(costs.get("commission", 0.00015)) + float(costs.get("slippage", 0.001))
    sell_cost = buy_cost + float(costs.get("tax_sell", 0.0015))
    band = float(cfg.get("strategy", {}).get("no_trade_band", 0.05))
    name_map = {u["code"]: u["name"] for u in cfg.get("universe", [])}

    client = KISClient(secrets, enable_orders=(live and enable_orders))
    if live:
        broker = LiveBroker(client,
                            order_type=cfg.get("order", {}).get("default_type", "limit"))
        mode_label = "LIVE"
    else:
        init_cash = float(cfg.get("paper", {}).get("initial_cash", 1_000_000))
        broker = PaperBroker(client, initial_cash=init_cash,
                             buy_cost=buy_cost, sell_cost=sell_cost)
        mode_label = "PAPER"

    notifier = Notifier(secrets.get("DISCORD_WEBHOOK_URL", ""))
    journal = Journal()

    holdings = broker.get_holdings()
    cash = broker.get_cash()
    equity = cash + sum(h.value for h in holdings.values())

    rk = risk.evaluate(equity, cfg)
    plan = planner.plan_today(client, cfg)

    # 현재가 캐시 (보유 + 후보)
    prices: dict[str, int] = {}

    def price(code):
        if code not in prices:
            prices[code] = broker.get_price(code)
        return prices[code]

    for c in list(holdings) + plan["ranked"]:
        price(c)

    # 손절·트레일링 (peaks 영속)
    peaks = state.load_json("peaks.json", {})
    hold_for_exit = {c: {"avg_price": h.avg_price, "qty": h.qty} for c, h in holdings.items()}
    force_sell = check_exits(hold_for_exit, prices, cfg, peaks)
    state.save_json("peaks.json", {c: peaks[c] for c in holdings if c in peaks})

    # 목표 정수주 (리스크 청산이면 전량)
    if rk["force_liquidate"]:
        target_shares: dict[str, int] = {}
        force_sell = {c: "리스크청산" for c in holdings}
    else:
        target_shares = baseline_target_shares(plan["ranked"], prices,
                                               plan["exposure"], equity, cfg,
                                               plan.get("weights"))

    holdings_qty = {c: h.qty for c, h in holdings.items()}
    orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
    if rk["block_buys"]:
        orders = [o for o in orders if o[0] == "SELL"]
        logger.warning("[리스크] 신규매수 차단: %s", "; ".join(rk["reasons"]))

    trades = []
    # 1) 매도 먼저(현금 확보)
    for _side, code, qty in [o for o in orders if o[0] == "SELL"]:
        p = price(code)
        if broker.sell(code, qty, p):
            journal.trade(mode_label, code, name_map.get(code, code), "SELL", qty, p,
                          force_sell.get(code, "목표축소/청산"))
            trades.append(("SELL", code, qty, p))
    # 2) 매수 (현금 한도 내)
    cash = broker.get_cash()
    for _side, code, qty in [o for o in orders if o[0] == "BUY"]:
        p = price(code)
        affordable = min(qty, int(cash // (p * (1 + buy_cost))))
        if affordable <= 0:
            continue
        if broker.buy(code, affordable, p):
            journal.trade(mode_label, code, name_map.get(code, code), "BUY", affordable, p,
                          plan["reason"][:40])
            trades.append(("BUY", code, affordable, p))
            cash -= p * affordable * (1 + buy_cost)

    # 사후 상태
    holdings_after = broker.get_holdings()
    equity_after = broker.get_cash() + sum(h.value for h in holdings_after.values())
    snapshot = {
        "mode": mode_label,
        "regime_level": plan["regime_level"],
        "exposure": plan["exposure"],
        "equity": equity_after,
        "cash": broker.get_cash(),
        "day_ret": rk["day_ret"],
        "drawdown": rk["drawdown"],
        "holdings": {c: {"name": name_map.get(c, h.name), "qty": h.qty, "cur": h.cur_price,
                         "value": h.value} for c, h in holdings_after.items()},
        "reason": plan["reason"],
        "risk_reasons": rk["reasons"],
        "trades": trades,
    }
    state.save_json("positions.json", snapshot)
    journal.daily(snapshot)

    notifier.send(_summary_msg(snapshot, trades))
    return snapshot


def _summary_msg(snap: dict, trades: list) -> str:
    lvl = {0: "0 RISK-OFF", 1: "1 NEUTRAL", 2: "2 RISK-ON", 3: "3 STRONG"}
    lines = [
        f"📊 [{snap['mode']}] 점검 완료",
        f"레짐: {lvl.get(snap['regime_level'], snap['regime_level'])} | 목표노출 {snap['exposure']*100:.0f}%",
        f"평가액: {snap['equity']:,.0f}원 (당일 {snap['day_ret']*100:+.2f}%, 낙폭 {snap['drawdown']*100:.1f}%)",
    ]
    if trades:
        lines.append("주문: " + ", ".join(f"{s} {c} {q}주" for s, c, q, _ in trades))
    else:
        lines.append("주문: 없음(목표 유지)")
    if snap["holdings"]:
        lines.append("보유: " + ", ".join(
            f"{h['name']} {h['qty']}주" for h in snap["holdings"].values()))
    else:
        lines.append("보유: 없음(현금)")
    if snap["risk_reasons"]:
        lines.append("⚠️ " + "; ".join(snap["risk_reasons"]))
    return "\n".join(lines)
