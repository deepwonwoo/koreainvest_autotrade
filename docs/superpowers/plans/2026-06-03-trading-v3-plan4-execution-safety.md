# Trading v3 — Plan 4: 실행·안전 (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** 무인 실거래 안전장치를 완성한다 — 장중 손절 전용 `guard` 모드 + 하드 가드레일(킬스위치·장시간·시세 sanity·주문상한) + 하이브리드 OS 스케줄러 가이드.

**Architecture:** 순수 가드 함수(`engine/guards.py`)를 trader의 공용 주문 실행기 `_guarded_execute`가 호출. `run_once`(아침 풀패스)와 신규 `run_guard`(장중 매도전용)가 같은 실행기를 공유. main에 `guard` 모드 추가.

**Tech Stack:** Python, pytest.

> 스펙 §6. 선행: Plan 1·2·3(완료).

---

### Task 1: 가드레일 순수 함수 (engine/guards.py)

**Files:** Create `src/engine/guards.py` · Test `tests/test_guards.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_guards.py`:
```python
import datetime as dt
from src.engine import guards


def _cfg():
    return {"guardrails": {"market_open": "09:00", "market_close": "15:20",
                           "price_max_change_pct": 31.0, "daily_max_orders": 12,
                           "max_order_notional_pct": 0.5}}


def test_is_tradeable_time():
    cfg = _cfg()
    wed_10 = dt.datetime(2026, 6, 3, 10, 0)      # 수 10:00
    sat_10 = dt.datetime(2026, 6, 6, 10, 0)      # 토
    wed_16 = dt.datetime(2026, 6, 3, 16, 0)      # 장 마감 후
    assert guards.is_tradeable_time(wed_10, cfg) is True
    assert guards.is_tradeable_time(sat_10, cfg) is False
    assert guards.is_tradeable_time(wed_16, cfg) is False


def test_price_sane():
    cfg = _cfg()
    assert guards.price_sane(50000, 3.2, cfg) is True
    assert guards.price_sane(0, 0, cfg) is False           # 0원 글리치
    assert guards.price_sane(50000, 45.0, cfg) is False    # 전일대비 45% = 비정상


def test_order_within_caps():
    cfg = _cfg()
    assert guards.order_within_caps(400_000, 1_000_000, day_count=0, cfg=cfg) is True
    assert guards.order_within_caps(600_000, 1_000_000, day_count=0, cfg=cfg) is False  # >50%
    assert guards.order_within_caps(100_000, 1_000_000, day_count=12, cfg=cfg) is False # 횟수초과


def test_halt_active(tmp_path):
    assert guards.halt_active(str(tmp_path)) is False
    (tmp_path / "HALT").write_text("stop")
    assert guards.halt_active(str(tmp_path)) is True
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_guards.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/engine/guards.py`:
```python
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
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/engine/guards.py tests/test_guards.py && git commit -m "feat: hard guardrails (kill-switch, market hours, price sanity, order caps)"`

---

### Task 2: config guardrails 섹션

**Files:** Modify `config/config.yaml`

- [ ] **Step 1: 추가** — `order:` 블록 아래에:
```yaml
# --- 무인 실거래 가드레일 (하드) ---
guardrails:
  market_open: "09:00"
  market_close: "15:20"        # 종가 동시호가 직전까지만 신규 주문
  price_max_change_pct: 31.0   # 전일대비 ±31%↑면 시세 글리치로 보고 주문 보류(KR 한도 30%)
  daily_max_orders: 12         # 하루 총 주문 건수 상한(폭주 방지)
  max_order_notional_pct: 0.5  # 단건 주문 ≤ 평가액의 50%
```

- [ ] **Step 2: 검증** — `python -c "import yaml; assert yaml.safe_load(open('config/config.yaml'))['guardrails']['daily_max_orders']==12; print('OK')"`

- [ ] **Step 3: 커밋** — `git add config/config.yaml && git commit -m "config: add guardrails section"`

---

### Task 3: trader 공용 실행기 + run_guard (가드레일 통합)

**Files:** Modify `src/engine/trader.py`

- [ ] **Step 1: trader.py 재작성** — `run_once`/`run_guard`가 공용 `_guarded_execute`를 쓰도록(전체 파일 교체). 핵심:
  - 시세는 `client.get_current_price`로 `quotes`{code:{price,change_rate}} 캐시.
  - `_guarded_execute(broker, cfg, orders, quotes, equity, mode_label, journal, name_map, reason_default, force_sell, buy_cost)`:
    - `guards.halt_active()` → 전체 차단(빈 trades).
    - `broker.is_live and not guards.is_tradeable_time(now,cfg)` → 보류.
    - `order_guard.json`{date,count} 로드/리셋.
    - 매도 먼저→매수. 각 주문: `price_sane` · 매수는 현금/`order_within_caps`로 수량 클립 · 실행 시 count++.
  - `run_once`(아침 풀패스): planner→baseline_target_shares→plan_orders→`_guarded_execute`.
  - `run_guard`(장중 매도전용): planner 호출 없이 보유 시세만, `check_exits`+서킷→force_sell, `plan_orders(qty, qty, ..., force_sell)`(매도만)→`_guarded_execute`. 스냅샷 mode="GUARD", regime_level은 직전 positions.json 값 재사용.

전체 코드(파일 교체):
```python
"""
트레이더 — 아침 풀패스(run_once) + 장중 매도전용 가드(run_guard).
공용 _guarded_execute 가 하드 가드레일(킬스위치·장시간·시세sanity·주문상한)을 적용.
"""
from __future__ import annotations

import datetime as dt
import logging

from src.kis.client import KISClient
from src.broker.paper import PaperBroker
from src.broker.live import LiveBroker
from src.engine import planner
from src.engine.baseline import plan_orders
from src.engine import guards
from src.portfolio.sizing import baseline_target_shares
from src.risk import manager as risk
from src.risk.manager import check_exits
from src.notify.discord import Notifier
from src.utils import state
from src.utils.logger import Journal

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def _setup(cfg, live, enable_orders):
    secrets = cfg["secrets"]
    costs = cfg.get("costs", {})
    buy_cost = float(costs.get("commission", 0.00015)) + float(costs.get("slippage", 0.001))
    sell_cost = buy_cost + float(costs.get("tax_sell", 0.0015))
    client = KISClient(secrets, enable_orders=(live and enable_orders))
    if live:
        broker = LiveBroker(client, order_type=cfg.get("order", {}).get("default_type", "limit"))
        label = "LIVE"
    else:
        init_cash = float(cfg.get("paper", {}).get("initial_cash", 1_000_000))
        broker = PaperBroker(client, initial_cash=init_cash, buy_cost=buy_cost, sell_cost=sell_cost)
        label = "PAPER"
    notifier = Notifier(secrets.get("DISCORD_WEBHOOK_URL", ""))
    return client, broker, label, buy_cost, notifier, Journal()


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
    if guards.halt_active():
        logger.warning("[HALT] state/HALT 존재 → 주문 전면 차단")
        return []
    now = dt.datetime.now(KST)
    if broker.is_live and not guards.is_tradeable_time(now, cfg):
        logger.warning("[가드] 장시간 외 → 실주문 보류")
        return []
    og = state.load_json("order_guard.json", {})
    today = state.today_str()
    if og.get("date") != today:
        og = {"date": today, "count": 0}
    trades = []
    cash = broker.get_cash()
    ordered = sorted(orders, key=lambda o: 0 if o[0] == "SELL" else 1)  # 매도 먼저
    for side, code, qty in ordered:
        q = quotes.get(code)
        if not q or not guards.price_sane(q["price"], q["change_rate"], cfg):
            logger.warning("[가드] %s 시세 비정상 → 건너뜀", code)
            continue
        price = q["price"]
        if side == "BUY":
            qty = min(qty, int(cash // (price * (1 + buy_cost))))
            if qty <= 0:
                continue
        if not guards.order_within_caps(price * qty, equity, og["count"], cfg):
            logger.warning("[가드] %s 주문상한 초과 → 건너뜀", code)
            continue
        ok = broker.sell(code, qty, price) if side == "SELL" else broker.buy(code, qty, price)
        if ok:
            og["count"] += 1
            if side == "BUY":
                cash -= price * qty * (1 + buy_cost)
            reason = force_sell.get(code, "목표축소/청산") if side == "SELL" else reason_default[:40]
            journal.trade(label, code, name_map.get(code, code), side, qty, price, reason)
            trades.append((side, code, qty, price))
    state.save_json("order_guard.json", og)
    return trades


def _snapshot(label, regime_level, exposure, broker, name_map, rk, reason, trades):
    holdings_after = broker.get_holdings()
    equity_after = broker.get_cash() + sum(h.value for h in holdings_after.values())
    snap = {
        "mode": label, "regime_level": regime_level, "exposure": exposure,
        "equity": equity_after, "cash": broker.get_cash(),
        "day_ret": rk["day_ret"], "drawdown": rk["drawdown"],
        "holdings": {c: {"name": name_map.get(c, h.name), "qty": h.qty,
                         "cur": h.cur_price, "value": h.value}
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
    equity = broker.get_cash() + sum(h.value for h in holdings.values())
    rk = risk.evaluate(equity, cfg)
    plan = planner.plan_today(client, cfg)

    quotes = _quotes(client, list(holdings) + plan["ranked"])
    prices = {c: q["price"] for c, q in quotes.items()}

    peaks = state.load_json("peaks.json", {})
    hold_exit = {c: {"avg_price": h.avg_price, "qty": h.qty} for c, h in holdings.items()}
    force_sell = check_exits(hold_exit, prices, cfg, peaks)
    state.save_json("peaks.json", {c: peaks[c] for c in holdings if c in peaks})

    if rk["force_liquidate"]:
        target_shares, force_sell = {}, {c: "리스크청산" for c in holdings}
    else:
        target_shares = baseline_target_shares(plan["ranked"], prices, plan["exposure"],
                                                equity, cfg, plan.get("weights"))
    holdings_qty = {c: h.qty for c, h in holdings.items()}
    orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
    if rk["block_buys"]:
        orders = [o for o in orders if o[0] == "SELL"]
        logger.warning("[리스크] 신규매수 차단: %s", "; ".join(rk["reasons"]))

    trades = _guarded_execute(broker, cfg, orders, quotes, equity, label, journal,
                              name_map, plan["reason"], force_sell, buy_cost)
    snap = _snapshot(label, plan["regime_level"], plan["exposure"], broker, name_map, rk,
                     plan["reason"], trades)
    journal.daily(snap)
    notifier.send(_summary_msg(snap, trades))
    return snap


def run_guard(cfg: dict, *, live: bool = False, enable_orders: bool = False) -> dict:
    """장중 매도전용 — 손절·트레일링·서킷만 점검(신규매수 없음)."""
    name_map = {u["code"]: u["name"] for u in cfg.get("universe", [])}
    band = float(cfg.get("strategy", {}).get("no_trade_band", 0.05))
    client, broker, label0, buy_cost, notifier, journal = _setup(cfg, live, enable_orders)
    label = "GUARD" if not live else "GUARD-LIVE"

    holdings = broker.get_holdings()
    equity = broker.get_cash() + sum(h.value for h in holdings.values())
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
    orders = plan_orders(holdings_qty, holdings_qty, prices, equity, band, force_sell)  # 매도만
    prev = state.load_json("positions.json", {})
    trades = _guarded_execute(broker, cfg, orders, quotes, equity, label, journal,
                              name_map, "가드매도", force_sell, buy_cost)
    reason = "장중 가드 점검" + (f" ({'; '.join(force_sell.values())})" if force_sell else "(이상無)")
    snap = _snapshot(label, prev.get("regime_level", -1), prev.get("exposure", 0),
                     broker, name_map, rk, reason, trades)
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
```

- [ ] **Step 2: import 확인** — `python -c "import src.engine.trader; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/trader.py && git commit -m "feat: guarded execution + intraday run_guard (sells-only stops)"`

---

### Task 4: main.py guard 모드

**Files:** Modify `main.py`

- [ ] **Step 1: cmd_guard 추가 + 라우팅** — `cmd_dryrun` 근처에:
```python
def cmd_guard(cfg, armed: bool):
    from src.engine.trader import run_guard
    live = armed
    if live:
        logger.warning("⚠️ GUARD-LIVE — 손절 시 실제 매도가 발생합니다.")
    snap = run_guard(cfg, live=live, enable_orders=live)
    logger.info("가드 완료. 평가액 %s원 주문 %d건", f"{snap['equity']:,.0f}", len(snap["trades"]))
```
`choices`에 `"guard"` 추가, 라우팅에 `elif args.mode == "guard": cmd_guard(cfg, args.i_understand_real_orders)`. docstring/help에 guard 설명 추가.

- [ ] **Step 2: 확인** — `python -c "import main; print('OK')"` && `python main.py guard 2>&1 | tail -3` (PAPER 가드, 주문 0 정상)

- [ ] **Step 3: 커밋** — `git add main.py && git commit -m "feat: add guard mode (intraday stop check)"`

---

### Task 5: OS 스케줄러 가이드

**Files:** Create `scripts/scheduler_setup.md`

- [ ] **Step 1: 가이드 작성** — 하이브리드 층1(결정론적) 등록법:
  - **Windows 작업 스케줄러** → 평일 08:30 `wsl bash -lc "cd ~/koreainvest_autotrade && python3 main.py live --i-understand-real-orders"`; 09:00~15:30 30분마다 `... main.py guard --i-understand-real-orders`; 15:00 `... guard ...`.
  - **WSL cron** 대안(crontab 예시).
  - 킬스위치: `touch state/HALT` 로 즉시 정지, `rm state/HALT` 로 재개.
  - dryrun/paper로 며칠 검증 후 `--i-understand-real-orders` 부여.

- [ ] **Step 2: 커밋** — `git add scripts/scheduler_setup.md && git commit -m "docs: hybrid OS scheduler setup guide + kill-switch"`

---

### Task 6: 전체 그린 + 런타임 확인

- [ ] **Step 1: 전체 테스트** — `python -m pytest -q` → all PASS
- [ ] **Step 2: guard 드라이런** — `python main.py guard` → PAPER 가드 정상(주문 0 또는 손절만)
- [ ] **Step 3: 킬스위치 확인** — `touch state/HALT && python main.py dryrun` → "[HALT] … 주문 전면 차단" 로그 후 주문 0, 그다음 `rm state/HALT`
- [ ] **Step 4: 백테스트 불변** — `python main.py backtest 20200101` 요약 동일

---

## Self-Review 메모
- 스펙 §6 커버: guard 모드(T3·T4)·킬스위치/시세sanity/장시간/주문상한(T1·T3)·스케줄러(T5). 알림은 보류(사용자 결정).
- 백테스트는 guards/trader 미사용 → 수치 불변(T6-S4).
- 타입 일관성: `guards.halt_active(state_dir)`, `is_tradeable_time(now,cfg)`, `price_sane(price,change_rate_pct,cfg)`, `order_within_caps(notional,equity,day_count,cfg)`; trader `_guarded_execute(...)`.
- 후속(Plan 5): journal review(`main.py review`) + 문서 최신화.
