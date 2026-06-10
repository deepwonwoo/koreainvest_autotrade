"""
트레이더 — 아침 풀패스(run_once) + 장중 매도전용 가드(run_guard).
공용 _guarded_execute 가 하드 가드레일(킬스위치·장시간·시세sanity·주문상한)을 적용.
백테스트와 동일한 build_baseline·size_positions·check_exits·plan_orders 사용.
"""
from __future__ import annotations

import datetime as dt
import logging

from src.kis.client import KISClient
from src.broker.paper import PaperBroker
from src.broker.live import LiveBroker
from src.engine import planner
from src.engine.baseline import plan_orders, should_rebalance, derisk_shares
from src.agent import schema
from src.engine import guards
from src.portfolio.sizing import baseline_target_shares, apply_sector_cap
from src.risk import manager as risk
from src.risk.manager import check_exits
from src.notify.discord import Notifier
from src.utils import state
from src.utils.logger import Journal

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def safe_run(fn, notifier=None, label: str = "run"):
    """fn 실행 중 예외 시 크래시 대신 로그+알림+None 반환(무인 안정성)."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        logger.exception("[%s] 실행 실패", label)
        if notifier is not None:
            try:
                notifier.send(f"⚠️ [{label}] 점검 실패(주문 없음): {e}")
            except Exception:  # noqa: BLE001
                pass
        return None


def _setup(cfg, live, enable_orders):
    secrets = cfg["secrets"]
    costs = cfg.get("costs", {})
    buy_cost = float(costs.get("commission", 0.00015)) + float(costs.get("slippage", 0.001))
    sell_cost = buy_cost + float(costs.get("tax_sell", 0.0015))
    client = KISClient(secrets, enable_orders=(live and enable_orders))
    state.set_scope("" if live else "paper")  # PAPER가 LIVE 상태·학습데이터 오염 방지
    if live:
        broker = LiveBroker(client, order_type=cfg.get("order", {}).get("default_type", "limit"))
        label = "LIVE"
        journal = Journal()
    else:
        init_cash = float(cfg.get("paper", {}).get("initial_cash", 1_000_000))
        broker = PaperBroker(client, initial_cash=init_cash, buy_cost=buy_cost, sell_cost=sell_cost)
        label = "PAPER"
        journal = Journal(journal_dir="journal/paper")
    notifier = Notifier(secrets.get("DISCORD_WEBHOOK_URL", ""))
    return client, broker, label, buy_cost, notifier, journal


def _quotes(client, codes):
    out = {}
    for c in codes:
        if c in out:
            continue
        try:
            q = client.get_current_price(c)
            out[c] = {"price": int(q["price"]), "change_rate": float(q.get("change_rate", 0))}
        except Exception as e:  # noqa: BLE001
            logger.warning("[시세] %s 조회 실패: %s", c, e)
    return out


def _guarded_execute(broker, cfg, orders, quotes, equity, label, journal, name_map,
                     reason_default, force_sell, buy_cost):
    """주문 집행 + 가드레일. 반환 (체결 trades, 건너뛴 skipped[{side,code,qty,why}]) —
    skipped는 스냅샷에 남겨 '왜 안 샀/안 팔았나'를 학습데이터로 보존."""
    skipped = []
    if guards.halt_active():
        logger.warning("[HALT] state/HALT 존재 → 주문 전면 차단")
        return [], [{"side": s, "code": c, "qty": q, "why": "HALT"} for s, c, q in orders]
    now = dt.datetime.now(KST)
    if broker.is_live and not guards.is_tradeable_time(now, cfg):
        logger.warning("[가드] 장시간 외 → 실주문 보류")
        return [], [{"side": s, "code": c, "qty": q, "why": "장시간외"} for s, c, q in orders]
    live = broker.is_live  # 주문상한 카운트는 실거래에만 적용(paper 테스트가 예산 소진 안 하게)
    og = state.load_json("order_guard.json", {})
    today = state.today_str()
    if og.get("date") != today:
        og = {"date": today, "count": 0}
    trades = []
    cash = None  # 매수 직전(=모든 매도 후)에 한 번 읽어 매도대금 반영
    ordered = sorted(orders, key=lambda o: 0 if o[0] == "SELL" else 1)  # 매도 먼저
    for side, code, qty in ordered:
        q = quotes.get(code)
        if not q or not guards.price_sane(q["price"], q["change_rate"], cfg):
            logger.warning("[가드] %s 시세 비정상 → 건너뜀", code)
            skipped.append({"side": side, "code": code, "qty": qty, "why": "시세이상"})
            continue
        price = q["price"]
        if side == "BUY":
            if cash is None:
                cash = broker.get_cash()
            qty = min(qty, int(cash // (price * (1 + buy_cost))))
            if qty <= 0:
                skipped.append({"side": side, "code": code, "qty": qty, "why": "현금부족"})
                continue
        if live and not guards.order_within_caps(price * qty, equity, og["count"], cfg):
            logger.warning("[가드] %s 주문상한 초과 → 건너뜀", code)
            skipped.append({"side": side, "code": code, "qty": qty, "why": "주문상한"})
            continue
        if side == "SELL":
            otype = "market" if code in force_sell else "limit"  # 손절·서킷은 확실 체결(시장가)
            ok = broker.sell(code, qty, price, otype)
        else:
            ok = broker.buy(code, qty, price, "limit")
        if ok:
            og["count"] += 1
            if side == "BUY":
                cash -= price * qty * (1 + buy_cost)
            reason = force_sell.get(code, "목표축소/청산") if side == "SELL" else reason_default[:40]
            journal.trade(label, code, name_map.get(code, code), side, qty, price, reason)
            trades.append((side, code, qty, price))
        else:
            skipped.append({"side": side, "code": code, "qty": qty, "why": "주문실패"})
    if live:
        state.save_json("order_guard.json", og)
    return trades, skipped


def _snapshot(label, regime_level, exposure, broker, name_map, rk, reason, trades):
    holdings_after = broker.get_holdings()
    equity_after = broker.equity()  # 총평가(미정산 매도대금 포함) — 과소계상 방지
    snap = {
        "mode": label, "regime_level": regime_level, "exposure": exposure,
        "equity": equity_after, "cash": broker.get_cash(),
        "day_ret": rk["day_ret"], "drawdown": rk["drawdown"],
        "holdings": {c: {"name": name_map.get(c, h.name), "qty": h.qty,
                         "avg_price": h.avg_price, "cur": h.cur_price,
                         "pnl_rate": round(h.cur_price / h.avg_price - 1, 4) if h.avg_price else 0,
                         "value": h.value}
                     for c, h in holdings_after.items()},
        "reason": reason, "risk_reasons": rk["reasons"], "trades": trades,
    }
    state.save_json("positions.json", snap)
    return snap


def run_once(cfg: dict, *, live: bool = False, enable_orders: bool = False) -> dict:
    name_map = {u["code"]: u["name"] for u in cfg.get("universe", [])}
    band = float(cfg.get("strategy", {}).get("no_trade_band", 0.05))
    client, broker, label, buy_cost, notifier, journal = _setup(cfg, live, enable_orders)

    holdings = broker.get_holdings()
    equity = broker.equity()  # 총평가(미정산 매도대금 포함) — 과소계상 방지
    rk = risk.evaluate(equity, cfg)
    plan = planner.plan_today(client, cfg)

    # baseline_ranked까지 시세 확보(veto/틸트로 빠진 종목도 baseline 측정 위해)
    quotes = _quotes(client, list(holdings) + plan["ranked"] + plan.get("baseline_ranked", []))
    prices = {c: q["price"] for c, q in quotes.items()}

    peaks = state.load_json("peaks.json", {})
    hold_exit = {c: {"avg_price": h.avg_price, "qty": h.qty} for c, h in holdings.items()}
    force_sell = check_exits(hold_exit, prices, cfg, peaks)
    state.save_json("peaks.json", {c: peaks[c] for c in holdings if c in peaks})

    # 리밸런스 게이팅 — 백테스트(rebalance_days 거래일)와 동일 주기.
    # 매일 풀리밸런스(휩쏘 재매수)는 검증 안 된 동작이라 금지.
    holdings_qty = {c: h.qty for c, h in holdings.items()}
    rebal_every = int(cfg.get("strategy", {}).get("rebalance_days", 20))
    reb = state.load_json("rebalance.json", {})
    do_rebal, reb = should_rebalance(reb, state.today_str(), rebal_every)

    if rk["force_liquidate"] or (plan["exposure"] <= 0 and holdings):
        target_shares, force_sell = {}, {c: "리스크/노출0 청산" for c in holdings}
        do_rebal = True   # 청산은 게이팅 무시(백테스트 동일)
    elif do_rebal:
        target_shares = baseline_target_shares(plan["ranked"], prices, plan["exposure"],
                                                equity, cfg, plan.get("weights"))
        target_shares = apply_sector_cap(target_shares, prices, equity,
                                         cfg.get("sectors", {}),
                                         float(cfg.get("risk", {}).get("max_sector_exposure", 1.0)))
    else:
        # 비리밸런스일: 보유 유지 + AI/레짐 노출 하향만 방어 반영(매도 전용)
        target_shares = derisk_shares(holdings_qty, prices, equity, plan["exposure"], band)
        logger.info("[게이팅] 리밸런스 대기(%d/%d일) — 신규매수 없음", reb.get("runs_since", 0), rebal_every)
    baseline_shares = baseline_target_shares(plan.get("baseline_ranked", plan["ranked"]),
                                             prices, plan.get("baseline_exposure", plan["exposure"]),
                                             equity, cfg)
    orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
    if rk["block_buys"]:
        orders = [o for o in orders if o[0] == "SELL"]
        logger.warning("[리스크] 신규매수 차단: %s", "; ".join(rk["reasons"]))

    trades, skipped = _guarded_execute(broker, cfg, orders, quotes, equity, label, journal,
                                       name_map, plan["reason"], force_sell, buy_cost)
    if do_rebal and not guards.halt_active():   # HALT로 못 했으면 리셋 안 함(다음 기회)
        reb["last_date"] = state.today_str()
        reb["runs_since"] = 0
    state.save_json("rebalance.json", reb)
    snap = _snapshot(label, plan["regime_level"], plan["exposure"], broker, name_map, rk,
                     plan["reason"], trades)
    snap["rebalanced"] = bool(do_rebal)
    snap["orders_planned"] = [list(o) for o in orders]
    snap["skipped"] = skipped
    snap["baseline_targets"] = baseline_shares
    snap["final_targets"] = target_shares
    state.save_json("positions.json", snap)   # baseline/final 포함해 완전 저장
    dec = state.load_json("decision.json", None)
    if dec:
        journal.archive("decisions.jsonl", dec)
    journal.daily(snap)
    notifier.send(_summary_msg(snap, trades))
    return snap


def run_guard(cfg: dict, *, live: bool = False, enable_orders: bool = False) -> dict:
    """장중 매도전용 — 손절·트레일링·서킷만 점검(신규매수 없음)."""
    name_map = {u["code"]: u["name"] for u in cfg.get("universe", [])}
    band = float(cfg.get("strategy", {}).get("no_trade_band", 0.05))
    client, broker, _label0, buy_cost, notifier, journal = _setup(cfg, live, enable_orders)
    label = "GUARD-LIVE" if live else "GUARD"

    holdings = broker.get_holdings()
    equity = broker.equity()  # 총평가(미정산 매도대금 포함) — 과소계상 방지
    rk = risk.evaluate(equity, cfg)

    quotes = _quotes(client, list(holdings))
    prices = {c: q["price"] for c, q in quotes.items()}

    peaks = state.load_json("peaks.json", {})
    hold_exit = {c: {"avg_price": h.avg_price, "qty": h.qty} for c, h in holdings.items()}
    force_sell = check_exits(hold_exit, prices, cfg, peaks)
    state.save_json("peaks.json", {c: peaks[c] for c in holdings if c in peaks})
    if rk["force_liquidate"]:
        force_sell = {c: "리스크청산" for c in holdings}

    holdings_qty = {c: h.qty for c, h in holdings.items()}
    # AI 노출 하향을 장중에도 방어 반영(매도 전용) — 신선한 decision만, 상향은 무시
    target_qty = dict(holdings_qty)
    dec = schema.load_decision(float(cfg.get("ops", {}).get("decision_max_age_hours", 12)))
    if dec is not None and not rk["force_liquidate"]:
        target_qty = derisk_shares(holdings_qty, prices, equity,
                                   float(dec["target_exposure"]), band)
        if target_qty != holdings_qty:
            logger.info("[가드] AI 노출 %.0f%% 디리스크 매도 적용", dec["target_exposure"] * 100)
    orders = plan_orders(holdings_qty, target_qty, prices, equity, band, force_sell)  # 매도만
    prev = state.load_json("positions.json", {})
    trades, skipped = _guarded_execute(broker, cfg, orders, quotes, equity, label, journal,
                                       name_map, "가드매도", force_sell, buy_cost)
    reason = "장중 가드 점검" + (f" ({'; '.join(force_sell.values())})" if force_sell else "(이상無)")
    snap = _snapshot(label, prev.get("regime_level", -1), prev.get("exposure", 0),
                     broker, name_map, rk, reason, trades)
    snap["orders_planned"] = [list(o) for o in orders]
    snap["skipped"] = skipped
    journal.daily(snap)
    if trades or rk["reasons"]:
        notifier.send(_summary_msg(snap, trades))
    return snap


def _summary_msg(snap: dict, trades: list) -> str:
    lvl = {0: "0 RISK-OFF", 1: "1 NEUTRAL", 2: "2 RISK-ON", 3: "3 STRONG"}
    lines = [
        f"📊 [{snap['mode']}] 점검 완료",
        f"레짐: {lvl.get(snap['regime_level'], snap['regime_level'])} | 목표노출 {snap['exposure']*100:.0f}%",
        f"평가액: {snap['equity']:,.0f}원 (당일 {snap['day_ret']*100:+.2f}%, 낙폭 {snap['drawdown']*100:.1f}%)",
    ]
    lines.append("주문: " + (", ".join(f"{s} {c} {q}주" for s, c, q, _ in trades) if trades else "없음"))
    if snap["holdings"]:
        lines.append("보유: " + ", ".join(f"{h['name']} {h['qty']}주" for h in snap["holdings"].values()))
    else:
        lines.append("보유: 없음(현금)")
    if snap["risk_reasons"]:
        lines.append("⚠️ " + "; ".join(snap["risk_reasons"]))
    return "\n".join(lines)
