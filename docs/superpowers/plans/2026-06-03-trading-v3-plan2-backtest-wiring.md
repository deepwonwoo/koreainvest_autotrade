# Trading v3 — Plan 2: 백테스트 + 레짐 결선 (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement task-by-task. Steps use checkbox (`- [ ]`).

**Goal:** Plan 1의 순수 모듈(`rank_candidates`·`size_positions`·`check_exits`)을 planner·trader·backtest에 결선해 런타임을 복구하고, 백테스트를 2020+·손절 반영·정수주 사이징으로 통일해 baseline 리포트를 재생성한다.

**Architecture:** 순수 결정 함수를 `engine/baseline.py`(build_baseline·plan_orders)와 `portfolio/sizing.py`(baseline_target_shares)에 모아, planner/trader/backtest가 모두 같은 함수로 종목·수량·청산을 산출한다(백테스트=실매매 동일 보장). ETF(etf_trend)는 제거.

**Tech Stack:** Python, pandas, pytest.

> 스펙: [2026-06-03-trading-system-v3-redesign-design.md](../specs/2026-06-03-trading-system-v3-redesign-design.md). 선행: Plan 1(완료).

---

### Task 1: 레짐 floor/ceiling 함수

**Files:** Modify `src/regime/regime.py` · Test `tests/test_regime_exposure.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_regime_exposure.py`:
```python
from src.regime.regime import exposure_floor_for_level, exposure_ceiling_for_level


def test_floor_and_ceiling(cfg):
    assert exposure_floor_for_level(0, cfg) == 0.0
    assert exposure_floor_for_level(1, cfg) == 0.35
    assert exposure_ceiling_for_level(1, cfg) == 0.55
    assert exposure_ceiling_for_level(3, cfg) == 1.0
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_regime_exposure.py -q` → FAIL (ImportError)

- [ ] **Step 3: 구현** — `src/regime/regime.py`의 `exposure_for_level`를 아래 둘로 교체:
```python
def exposure_floor_for_level(level: int, cfg: dict) -> float:
    table = cfg.get("regime", {}).get(
        "exposure_floor_by_level", {0: 0.0, 1: 0.35, 2: 0.55, 3: 0.85})
    table = {int(k): float(v) for k, v in table.items()}
    return table.get(int(level), 0.0)


def exposure_ceiling_for_level(level: int, cfg: dict) -> float:
    table = cfg.get("regime", {}).get(
        "exposure_ceiling_by_level", {0: 0.0, 1: 0.55, 2: 0.85, 3: 1.0})
    table = {int(k): float(v) for k, v in table.items()}
    return table.get(int(level), 0.0)
```

- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_regime_exposure.py -q` → PASS

- [ ] **Step 5: 커밋** — `git add src/regime/regime.py tests/test_regime_exposure.py && git commit -m "feat: regime exposure floor/ceiling functions"`

---

### Task 2: baseline_target_shares (사이징 래퍼)

**Files:** Modify `src/portfolio/sizing.py` · Test `tests/test_baseline_shares.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_baseline_shares.py`:
```python
from src.portfolio.sizing import baseline_target_shares


def test_baseline_shares_uses_floor_and_affordability(cfg):
    ranked = ["005930", "034220"]
    prices = {"005930": 360_500, "034220": 16_690}
    # equity 1,000,000, exposure 0.35 → investable 350,000; N=1; budget=min(350000, 0.35*1e6)=350000
    got = baseline_target_shares(ranked, prices, exposure=0.35,
                                 equity=1_000_000, cfg=cfg)
    assert got == {"034220": 350_000 // 16_690}   # 비싼주 제외, 싼주 1슬롯


def test_zero_exposure_empty(cfg):
    assert baseline_target_shares(["005930"], {"005930": 100}, 0.0, 1_000_000, cfg) == {}
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_baseline_shares.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/portfolio/sizing.py`에 추가:
```python
def baseline_target_shares(ranked_codes: list[str], prices: dict[str, int],
                           exposure: float, equity: float, cfg: dict) -> dict[str, int]:
    """레짐 노출 + 소수정예 규칙으로 종목별 목표 정수주 산출."""
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    investable = exposure * equity
    n = target_position_count(investable,
                              float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    return size_positions(ranked_codes, prices, investable, n,
                          float(rcfg.get("per_name_cap", 0.35)), equity)
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/portfolio/sizing.py tests/test_baseline_shares.py && git commit -m "feat: baseline_target_shares wrapper (regime exposure + 소수정예)"`

---

### Task 3: build_baseline + plan_orders (engine/baseline.py)

**Files:** Create `src/engine/baseline.py` · Test `tests/test_baseline_engine.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_baseline_engine.py`:
```python
import pandas as pd
from src.engine.baseline import build_baseline, plan_orders


def _panel(prices_by_code):
    out = {}
    for code, closes in prices_by_code.items():
        n = len(closes)
        dates = [f"2020{1+i//28:02d}{1+i%28:02d}" for i in range(n)]
        out[code] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                                  "low": closes, "close": closes, "volume": [1]*n})
    return out


def test_build_baseline_picks_uptrend(cfg):
    up = [100 + i for i in range(210)]        # 강한 상승 → 적격
    down = [300 - i*0.5 for i in range(210)]  # 하락 → 부적격
    panel = _panel({"UP": up, "DOWN": down})
    index_close = pd.Series(up, index=panel["UP"]["date"])
    b = build_baseline(panel, index_close, cfg)
    assert b["level"] >= 1 and b["exposure"] > 0
    assert b["ranked"][0] == "UP" and "DOWN" not in b["ranked"]


def test_plan_orders_buy_sell_and_band():
    holdings = {"A": 10, "B": 5}
    targets = {"A": 10, "C": 3}               # A 유지, B 청산, C 신규
    prices = {"A": 100, "B": 100, "C": 100}
    orders = plan_orders(holdings, targets, prices, equity=10000, band=0.05)
    assert ("SELL", "B", 5) in orders
    assert ("BUY", "C", 3) in orders
    assert all(o[1] != "A" for o in orders)   # A 변화 없음


def test_plan_orders_force_sell():
    orders = plan_orders({"A": 10}, {"A": 10}, {"A": 100}, 10000, 0.05,
                         force_sell={"A": "손절"})
    assert ("SELL", "A", 10) in orders
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현** — `src/engine/baseline.py`:
```python
"""baseline 의사결정 순수 함수 — 백테스트·실매매 공통."""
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
    reason = f"레짐 레벨 {level}, 적격후보 {len(ranked)}종, baseline노출 {exposure:.0%}"
    return {"level": level, "exposure": exposure, "ranked": ranked, "reason": reason}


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
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/engine/baseline.py tests/test_baseline_engine.py && git commit -m "feat: build_baseline + plan_orders pure decision helpers"`

---

### Task 4: planner 결선 (etf_trend 제거)

**Files:** Modify `src/engine/planner.py`

- [ ] **Step 1: planner.plan_today 재작성** — `_plan_etf_trend`·`_plan_stock_momentum` 제거, 아래로 교체(파일 상단 import에 `from src.engine.baseline import build_baseline`, `from src.data.history import build_price_panel` 유지, `select_targets`/`exposure_for_level` import 제거):
```python
def plan_today(client, cfg: dict) -> dict:
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    universe = [u["code"] for u in cfg["universe"]]
    proxy = cfg["strategy"].get("etf_code", "069500")
    panel = build_price_panel(client, universe + [proxy], _hist_start(), end)
    if proxy not in panel:
        raise RuntimeError(f"지수 프록시 {proxy} 데이터 없음")
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in universe if c in panel}  # 거래 유니버스(ETF 제외)
    b = build_baseline(panel_trade, index_close, cfg)
    plan = {"ranked": b["ranked"], "regime_level": b["level"],
            "exposure": b["exposure"], "reason": b["reason"], "mode": "stock_momentum"}
    plan = _apply_ai_decision(plan, cfg)
    logger.info("[계획] 레짐=%d 노출=%.0f%% 후보=%s",
                plan["regime_level"], plan["exposure"] * 100, plan["ranked"][:5])
    return plan
```

- [ ] **Step 2: `_apply_ai_decision` 갱신** — 노출 하향만 반영(Plan 3에서 v2 확장). 기존 `plan["targets"]` 스케일 코드를 노출만 낮추도록 단순화:
```python
def _apply_ai_decision(plan: dict, cfg: dict) -> dict:
    max_age = float(cfg.get("ops", {}).get("decision_max_age_hours", 12))
    dec = schema.load_decision(max_age)
    if not dec:
        return plan
    ai_exp = dec["max_exposure"]
    if ai_exp < plan["exposure"]:
        plan["exposure"] = ai_exp
        plan["reason"] += f" | AI 보수화 노출→{ai_exp:.0%}({dec['reason']})"
        logger.info("[AI] 노출 하향 → %.0f%%", ai_exp * 100)
    return plan
```

- [ ] **Step 3: import 확인** — `python -c "import src.engine.planner; print('OK')"` → OK

- [ ] **Step 4: 커밋** — `git add src/engine/planner.py && git commit -m "refactor: planner uses build_baseline, drop etf_trend"`

---

### Task 5: trader 결선 (사이징·청산·peaks)

**Files:** Modify `src/engine/trader.py`

- [ ] **Step 1: run_once 재작성** — 목표를 `baseline_target_shares`로, 청산은 `check_exits`, 주문은 `plan_orders`로. 핵심 블록(평가 이후)을 아래로 교체:
```python
    from src.portfolio.sizing import baseline_target_shares
    from src.engine.baseline import plan_orders
    from src.risk.manager import check_exits

    holdings = broker.get_holdings()          # {code: Holding(qty, avg_price, cur_price...)}
    cash = broker.get_cash()
    equity = cash + sum(h.value for h in holdings.values())

    rk = risk.evaluate(equity, cfg)
    plan = planner.plan_today(client, cfg)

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

    if rk["force_liquidate"]:
        target_shares = {}
        force_sell = {c: "리스크청산" for c in holdings}
    else:
        target_shares = baseline_target_shares(plan["ranked"], prices,
                                               plan["exposure"], equity, cfg)
    holdings_qty = {c: h.qty for c, h in holdings.items()}
    orders = plan_orders(holdings_qty, target_shares, prices, equity, band, force_sell)
    if rk["block_buys"]:
        orders = [o for o in orders if o[0] == "SELL"]
        logger.warning("[리스크] 신규매수 차단: %s", "; ".join(rk["reasons"]))

    trades = []
    for side, code, qty in [o for o in orders if o[0] == "SELL"]:
        if broker.sell(code, qty, price(code)):
            journal.trade(mode_label, code, name_map.get(code, code), "SELL", qty, price(code),
                          force_sell.get(code, "목표축소"))
            trades.append(("SELL", code, qty, price(code)))
    cash = broker.get_cash()
    for side, code, qty in [o for o in orders if o[0] == "BUY"]:
        p = price(code)
        affordable = min(qty, int(cash // (p * (1 + buy_cost))))
        if affordable <= 0:
            continue
        if broker.buy(code, affordable, p):
            journal.trade(mode_label, code, name_map.get(code, code), "BUY", affordable, p,
                          plan["reason"][:40])
            trades.append(("BUY", code, affordable, p))
            cash -= p * affordable * (1 + buy_cost)
```
(이후 사후상태 스냅샷 블록은 기존 유지하되 `plan["exposure"]`·`plan["regime_level"]` 그대로 사용.)

- [ ] **Step 2: import·구조 확인** — `python -c "import src.engine.trader; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/trader.py && git commit -m "refactor: trader uses sizing + exits + plan_orders, persist peaks"`

---

### Task 6: main.py status/plan 갱신

**Files:** Modify `main.py`

- [ ] **Step 1: cmd_status 갱신** — `plan['targets']` → `plan['ranked']`:
```python
    plan = planner.plan_today(client, cfg)
    print(f"\n[오늘 계획] 레짐={plan['regime_level']} 노출={plan['exposure']*100:.0f}%")
    print(f"  사유: {plan['reason']}")
    print(f"  후보(점수순): {plan['ranked'][:5] or '현금 보유'}\n")
```

- [ ] **Step 2: 확인** — `python -c "import main; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add main.py && git commit -m "refactor: status/plan show ranked candidates"`

---

### Task 7: 백테스트 엔진 통일 (손절·정수주·floor)

**Files:** Modify `src/backtest/engine.py` · Modify `scripts/run_backtest.py` · Test `tests/test_backtest_engine.py`

- [ ] **Step 1: 실패 테스트(합성 패널, API 불필요)**

`tests/test_backtest_engine.py`:
```python
import pandas as pd
from src.backtest.engine import run_backtest


def _panel(closes_by_code, start="20200101"):
    out = {}
    for code, closes in closes_by_code.items():
        n = len(closes)
        base = pd.Timestamp(start)
        dates = [(base + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(n)]
        out[code] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                                  "low": closes, "close": closes, "volume": [1]*n})
    return out


def test_backtest_runs_and_returns_equity(cfg):
    cfg = {**cfg, "backtest": {"initial_capital": 1_000_000},
           "costs": {"commission": 0.00015, "slippage": 0.001, "tax_sell": 0.0015}}
    up = [100 + i for i in range(260)]
    panel = _panel({"005930": up})
    index_close = pd.Series(up, index=panel["005930"]["date"])
    res = run_backtest(panel, index_close, cfg, use_regime=True)
    assert "equity" in res and len(res["equity"]) > 0
    assert res["equity"].iloc[-1] > 0
```

- [ ] **Step 2: 실패/현행 확인** — `python -m pytest tests/test_backtest_engine.py -q` (현 엔진이 `exposure_for_level` 참조 → FAIL 가능)

- [ ] **Step 3: 엔진 재작성** — `src/backtest/engine.py`의 `run_backtest` 내부를 baseline 함수로 통일:
  - import: `from src.strategy.trend_swing import compute_signals, rank_candidates`, `from src.portfolio.sizing import baseline_target_shares`, `from src.regime.regime import confirmed_regime, exposure_floor_for_level`, `from src.risk.manager import check_exits`, `from src.engine.baseline import plan_orders`.
  - 보유를 `{code: {"qty", "avg_price"}}` + `peaks{}`로 추적.
  - 매일: `force_sell = check_exits(holdings_dict, prices_today, cfg, peaks)` 적용(전량 매도, 비용 차감).
  - 리밸런스일(`rebal_every`)에: `exposure = exposure_floor_for_level(level_dprev, cfg)` (use_regime) 또는 `fixed_exposure`; `ranked = rank_candidates(elig.loc[dprev], score.loc[dprev])`; `target_shares = baseline_target_shares(ranked, prices_today, exposure, equity, cfg)`; `orders = plan_orders(qty_map, target_shares, prices_today, equity, band)`; 비용 반영해 cash/holdings 갱신, avg_price 갱신.
  - RISK-OFF(exposure<=0): 전량 청산.
  - 반환 dict 키(`equity`, `regime`, `trade_days`, `turnover_x`, `final_cash`, `n_dates`)는 유지.

- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_backtest_engine.py -q` → PASS

- [ ] **Step 5: run_backtest.py 정리** — ETF 전략(①) 제거, `exposure_by_level` 참조 삭제, 리포트를 ②종목+레짐 ON / ③레짐 OFF / ④벤치마크 3종으로. "합성 데이터" 경고문을 정확히 수정(소스 교차일치·생존편향·강세장 regime 캐비엇).

- [ ] **Step 6: 커밋** — `git add src/backtest/engine.py scripts/run_backtest.py tests/test_backtest_engine.py && git commit -m "refactor: unify backtest with stops + 소수정예 sizing + regime floor; drop ETF strategy"`

---

### Task 8: 실백테스트 실행 + 전체 그린

- [ ] **Step 1: 전체 단위테스트** — `python -m pytest -q` → all PASS

- [ ] **Step 2: 실 백테스트(2020+) 실행** — `python main.py backtest 20200101 2>&1 | tail -40` (KIS 일봉 수집 수십초). 리포트 `docs/backtest_report.md` 갱신 확인.

- [ ] **Step 3: 런타임 복구 확인(주문 0)** — `python main.py plan` → 레짐·노출·후보 JSON 출력(에러 없이).

- [ ] **Step 4: 커밋** — `git add docs/backtest_report.md && git commit -m "docs: regenerate backtest report (2020+, stops, 소수정예)"`

---

## Self-Review 메모
- 스펙 커버리지: 레짐 floor/ceiling(§4)→T1, 소수정예 사이징 결선(§3-3)→T2·T5·T7, baseline/주문(§2-2,§3-5)→T3·T5, planner/trader/main 결선→T4·T5·T6, 백테스트 통일·2020+·손절(§3-4,§7)→T7·T8.
- 타입 일관성: `build_baseline(panel,index_close,cfg)→{level,exposure,ranked,reason}`, `plan_orders(holdings,target_shares,prices,equity,band,force_sell)`, `baseline_target_shares(ranked_codes,prices,exposure,equity,cfg)`, `check_exits(holdings,prices,cfg,peaks)` — 전 태스크 동일.
- AI v2(틸트/veto/양방향)·flows·collect·Cowork·guard·가드레일은 Plan 3~4.
