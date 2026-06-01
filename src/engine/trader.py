"""
트레이더 — 1회 점검·체결 패스(run_once).

하루 한 번 실행하면: 평가→리스크체크→오늘목표 산출→보유와 차이만큼 주문→기록.
v1의 '하루종일 도는 루프'를 버리고 멱등적 단발 실행으로 단순·안정·재시작가능.
"""
from __future__ import annotations

import logging

from src.kis.client import KISClient
from src.broker.paper import PaperBroker
from src.broker.live import LiveBroker
from src.engine import planner
from src.risk import manager as risk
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
    targets_w = {} if rk["force_liquidate"] else plan["targets"]

    # 현재가 캐시
    prices: dict[str, int] = {}

    def price(code):
        if code not in prices:
            prices[code] = broker.get_price(code)
        return prices[code]

    # 목표 주식수
    target_shares: dict[str, int] = {}
    for code, w in targets_w.items():
        p = price(code)
        if p > 0:
            target_shares[code] = int((w * equity) // p)

    trades = []

    # 1) 매도/축소 (현금 확보) — 청산은 밴드 무시
    for code, h in list(holdings.items()):
        p = price(code)
        tgt = target_shares.get(code, 0)
        if tgt < h.qty:
            if tgt > 0 and equity > 0 and abs((p * tgt - p * h.qty) / equity) < band:
                continue
            sell_q = h.qty - tgt
            if broker.sell(code, sell_q, p):
                journal.trade(mode_label, code, name_map.get(code, h.name), "SELL", sell_q, p,
                              "목표축소/청산" + ("/리스크" if rk["force_liquidate"] else ""))
                trades.append(("SELL", code, sell_q, p))

    # 2) 매수/증대 (리스크로 매수차단이면 생략)
    if not rk["block_buys"]:
        cash = broker.get_cash()
        for code, tgt in target_shares.items():
            cur = holdings[code].qty if code in holdings else 0
            if tgt <= cur:
                continue
            p = price(code)
            if cur > 0 and equity > 0 and abs((p * tgt - p * cur) / equity) < band:
                continue
            cost_per = p * (1 + buy_cost)
            buy_q = min(tgt - cur, int(cash // cost_per))
            if buy_q <= 0:
                continue
            if broker.buy(code, buy_q, p):
                journal.trade(mode_label, code, name_map.get(code, code), "BUY", buy_q, p, plan["reason"][:40])
                trades.append(("BUY", code, buy_q, p))
                cash -= cost_per * buy_q
    elif rk["block_buys"]:
        logger.warning("[리스크] 신규매수 차단: %s", "; ".join(rk["reasons"]))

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
