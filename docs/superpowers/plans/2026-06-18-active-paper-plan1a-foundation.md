# Active Paper Strategies — Plan 1A (Foundation + Daily Active Swing) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a strategy-plugin layer and named PAPER "sleeves" so an aggressive **daily active-swing** strategy runs in paper (no real money), comparable against the live slow strategy and KODEX200 — proving with data whether active beats slow/benchmark.

**Architecture:** A new `Strategy` plugin (`universe` + `propose_targets` + `effective_cfg`) feeds a generic paper runner (`run_sleeve`) that reuses the EXISTING hard-rule pipeline (`check_exits` → `risk.evaluate` → `plan_orders` → `_guarded_execute` → `_snapshot`). The live `run_once`/`run_guard` paths are **not touched** (invariant #2: slow real-money behavior unchanged). Sleeves isolate state/journal via `state.set_scope("paper/<name>")` (already supported). A `compare` report and a screening tool round out the experiment surface.

**Tech Stack:** Python 3, pandas, pytest. No new third-party deps. Reuses `src/strategy/trend_swing.compute_signals`, `src/portfolio/sizing.baseline_target_shares`, `src/regime/regime`, `src/engine/baseline.plan_orders`, `src/engine/trader._quotes/_guarded_execute/_snapshot`, `src/risk/manager`.

**Deliberate deviation from spec §3-1 (documented, for safety):** The spec suggests *moving* `run_once`'s logic into a `TrendSwingStrategy`. To guarantee invariant #2 (live behavior provably unchanged), Plan 1A does **not** refactor `run_once`. The `Strategy` interface is consumed only by the new paper runner. `TrendSwingStrategy` is **not built** in 1A (YAGNI — no configured sleeve uses it). A future refactor can migrate `run_once` once the interface is proven in paper.

---

## File Structure

| File | Responsibility | Action |
|---|---|---|
| `src/strategy/base.py` | `StrategyContext` dataclass, `Strategy` base, registry (`register`/`get_strategy`) | Create |
| `src/strategy/active_swing.py` | `ActiveSwingStrategy` + pure helpers (`compute_active_ranked`, `active_exposure`, `active_cfg`) | Create |
| `src/engine/sleeve.py` | `load_sleeves(cfg)`, `run_sleeve(cfg, sleeve)` — generic paper runner glue | Create |
| `src/engine/compare.py` | `series_metrics`, `benchmark_cum`, `build_compare(cfg)` — comparison report | Create |
| `scripts/screen_active_universe.py` | Operational tool: rank candidate codes by liquidity/vol/price → print `universes.active` YAML | Create |
| `config/config.yaml` | Add `active_swing` params, `universes.active`, `paper_sleeves` | Modify |
| `main.py` | Add `paper-run` and `compare` subcommands + `--sleeve`/`--all` args | Modify |
| `tests/test_strategy_base.py` | Registry + context tests | Create |
| `tests/test_active_swing.py` | Signal/exposure/targets unit tests | Create |
| `tests/test_sleeve.py` | `run_sleeve` smoke test with fakes | Create |
| `tests/test_compare.py` | Metrics + report tests | Create |

---

## Task 1: Strategy interface + registry

**Files:**
- Create: `src/strategy/base.py`
- Test: `tests/test_strategy_base.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_strategy_base.py
import pandas as pd
import pytest
from src.strategy.base import Strategy, StrategyContext, register, get_strategy


def test_context_holds_inputs_and_meta_defaults_empty():
    ctx = StrategyContext(panel={}, index_close=pd.Series(dtype=float), prices={},
                          holdings_qty={}, equity=1_000_000.0, cfg={}, decision=None,
                          today="2026-06-18")
    assert ctx.equity == 1_000_000.0
    assert ctx.meta == {}          # side-channel for diagnostics, starts empty


def test_registry_roundtrip_and_unknown_raises():
    class Dummy(Strategy):
        name = "dummy_x"
        def universe(self, cfg): return ["005930"]
        def propose_targets(self, ctx): return {"005930": 1}
    register(Dummy())
    s = get_strategy("dummy_x")
    assert s.universe({}) == ["005930"]
    assert s.effective_cfg({"a": 1}) == {"a": 1}   # base default = passthrough
    with pytest.raises(KeyError):
        get_strategy("nope_strategy")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy_base.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.strategy.base'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/strategy/base.py
"""전략 플러그인 인터페이스 — 느린/액티브 전략을 같은 파이프라인에 끼운다.

Strategy 는 universe() 와 propose_targets() 만 책임진다(무엇을 살지).
손절·서킷·가드레일·집행은 공통 파이프라인(run_sleeve)이 담당한다(어떻게 안전하게).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class StrategyContext:
    panel: dict             # {code: 일봉 DataFrame}
    index_close: pd.Series  # 레짐 프록시 종가
    prices: dict            # {code: 현재가}
    holdings_qty: dict      # {code: 보유주수}
    equity: float
    cfg: dict               # effective_cfg 적용된 설정
    decision: dict | None   # AI decision.json (신선분)
    today: str
    meta: dict = field(default_factory=dict)  # 전략이 진단치(레짐/노출)를 되돌려주는 통로


class Strategy:
    """전략 베이스. 하위 클래스가 universe/propose_targets 를 구현."""
    name: str = "base"

    def universe(self, cfg: dict) -> list[str]:
        raise NotImplementedError

    def effective_cfg(self, cfg: dict) -> dict:
        """전략별 파라미터(MA·트레일링 등)를 cfg 에 주입한 사본 반환. 기본=무변경."""
        return cfg

    def propose_targets(self, ctx: StrategyContext) -> dict[str, int]:
        """목표 보유 주수 {code: qty} 반환."""
        raise NotImplementedError


_REGISTRY: dict[str, "Strategy"] = {}


def register(strategy: "Strategy") -> None:
    _REGISTRY[strategy.name] = strategy


def get_strategy(name: str) -> "Strategy":
    if name not in _REGISTRY:
        raise KeyError(f"unknown strategy: {name!r} (registered: {sorted(_REGISTRY)})")
    return _REGISTRY[name]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_strategy_base.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/strategy/base.py tests/test_strategy_base.py
git commit -m "feat(strategy): Strategy plugin interface + registry

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 2: Config — active_swing params, active universe, paper sleeves

**Files:**
- Modify: `config/config.yaml` (append three blocks after the existing `ops:` block at the end)
- Test: `tests/test_active_config.py` (Create)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_active_config.py
from src.kis.client import load_config


def test_active_config_blocks_present():
    cfg = load_config("config")
    a = cfg["active_swing"]
    assert a["ma_fast"] == 5 and a["ma_slow"] == 20
    assert a["momentum_lookback"] == 20
    assert a["trailing_stop"] == -0.05
    active_uni = cfg["universes"]["active"]
    assert isinstance(active_uni, list) and len(active_uni) >= 10
    sleeves = {s["name"]: s for s in cfg["paper_sleeves"]}
    assert sleeves["active-daily-1m"]["capital"] == 1_000_000
    assert sleeves["active-daily-5m"]["capital"] == 5_000_000
    assert sleeves["active-daily-1m"]["strategy"] == "active_swing"
    assert sleeves["active-daily-1m"]["universe"] == "active"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_active_config.py -v`
Expected: FAIL with `KeyError: 'active_swing'`

- [ ] **Step 3: Append the config blocks**

Append to the END of `config/config.yaml` (after the `ops:` block, lines ~122-125):

```yaml

# --- 액티브 스윙(paper 전용) 파라미터 ---
# 느린 전략과 의도적으로 다르게: 빠른 MA·짧은 모멘텀·타이트 트레일링·매일 재배분.
active_swing:
  ma_fast: 5
  ma_slow: 20
  momentum_lookback: 20      # 단기 모멘텀(순위 빠르게 교체)
  trailing_stop: -0.05       # 타이트 트레일링(액티브 슬리브 전용)
  max_positions: 5
  min_position_value: 150000 # 액티브는 더 잘게(저가 종목 포함 → 100만에서도 분산)

# --- 유니버스 키 ---
# active = 액티브 슬리브 전용 후보. scripts/screen_active_universe.py 로 정제 후 핀.
# (아래는 부팅용 기본 = 현 대형주 중 유동성 좋은 종목. 스크리너 결과로 교체할 것.)
universes:
  active:
    - "005930"   # 삼성전자
    - "000660"   # SK하이닉스
    - "035420"   # NAVER
    - "005380"   # 현대차
    - "000270"   # 기아
    - "035720"   # 카카오
    - "051910"   # LG화학
    - "006360"   # GS건설
    - "017670"   # SK텔레콤
    - "009150"   # 삼성전기
    - "011070"   # LG이노텍
    - "034220"   # LG디스플레이
    - "010950"   # S-Oil
    - "003490"   # 대한항공

# --- 모의(paper) 슬리브 정의 ---
# paper-run 이 순회 실행. 실주문 절대 없음(구조적으로 PaperBroker).
paper_sleeves:
  - name: active-daily-1m
    strategy: active_swing
    capital: 1000000
    universe: active
  - name: active-daily-5m
    strategy: active_swing
    capital: 5000000
    universe: active
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_active_config.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add config/config.yaml tests/test_active_config.py
git commit -m "feat(config): active_swing params + active universe + paper sleeves

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 3: ActiveSwingStrategy — pure helpers (signals, exposure)

**Files:**
- Create: `src/strategy/active_swing.py`
- Test: `tests/test_active_swing.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_active_swing.py
import pandas as pd
from src.strategy.active_swing import active_cfg, active_exposure, compute_active_ranked

CFG = {
    "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                 "max_positions": 5, "min_position_value": 250000, "etf_code": "069500"},
    "risk": {"trailing_stop": -0.10, "per_name_cap": 0.35},
    "active_swing": {"ma_fast": 5, "ma_slow": 20, "momentum_lookback": 20,
                     "trailing_stop": -0.05, "max_positions": 5, "min_position_value": 150000},
    "regime": {"index_ma_long": 200, "index_ma_mid": 60, "confirm_days": 3,
               "exposure_ceiling_by_level": {0: 0.0, 1: 0.9, 2: 1.0, 3: 1.0}},
}


def test_active_cfg_overrides_strategy_and_risk():
    eff = active_cfg(CFG)
    assert eff["strategy"]["ma_fast"] == 5 and eff["strategy"]["ma_slow"] == 20
    assert eff["strategy"]["momentum_lookback"] == 20
    assert eff["strategy"]["min_position_value"] == 150000
    assert eff["risk"]["trailing_stop"] == -0.05
    # 원본 불변(깊은 복사)
    assert CFG["strategy"]["ma_fast"] == 20 and CFG["risk"]["trailing_stop"] == -0.10


def test_active_exposure_uses_ceiling_no_floor_and_clamps_ai_down():
    # 레짐 2 천장 1.0, AI 없음 → 1.0 (floor 무시)
    assert active_exposure(2, None, CFG) == 1.0
    # 레짐 0 → 0 (RISK-OFF 축소)
    assert active_exposure(0, None, CFG) == 0.0
    # AI 0.4 → min(1.0, 0.4) = 0.4 (하향만)
    assert active_exposure(2, {"target_exposure": 0.4}, CFG) == 0.4
    # AI 가 천장보다 높게 요구해도 천장 클램프
    assert active_exposure(1, {"target_exposure": 1.0}, CFG) == 0.9


def _rising_panel(codes, days=80, base=10000, step=50):
    dates = [f"2026{(1 + i // 28):02d}{(1 + i % 28):02d}" for i in range(days)]
    panel = {}
    for k, c in enumerate(codes):
        closes = [base + step * i + k * 7 for i in range(days)]
        panel[c] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                                 "low": closes, "close": closes, "volume": [1000] * days})
    return panel, pd.Series(closes, index=dates, dtype=float)


def test_compute_active_ranked_filters_vetoes_and_ranks():
    codes = ["005930", "000660", "035420"]
    panel, index_close = _rising_panel(codes)
    eff = active_cfg(CFG)
    ranked, level = compute_active_ranked(panel, index_close, {"vetoes": ["035420"]}, eff)
    assert "035420" not in ranked         # veto 제거
    assert set(ranked) <= {"005930", "000660"}
    assert isinstance(level, int)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_active_swing.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.strategy.active_swing'`

- [ ] **Step 3: Write minimal implementation (helpers only; class in Task 4)**

```python
# src/strategy/active_swing.py
"""데일리 액티브 스윙(paper 전용) — 빠른 MA·짧은 모멘텀·매일 재배분.

느린 전략(trend_swing)과 같은 신호 엔진을 재사용하되 파라미터만 공격적으로:
적격 = 종가>MA5 & 종가>MA20, 점수 = 20일 모멘텀. 노출은 레짐 하드천장(floor 없음)
+ AI 하향 클램프. 사이징은 baseline_target_shares 재사용(매수가능 필터·자본별 N).
"""
from __future__ import annotations

import copy

import pandas as pd

from src.strategy.base import Strategy, StrategyContext, register
from src.strategy.trend_swing import compute_signals, rank_candidates
from src.regime.regime import confirmed_regime, exposure_ceiling_for_level
from src.portfolio.sizing import baseline_target_shares


def active_cfg(cfg: dict) -> dict:
    """active_swing 파라미터를 strategy/risk 에 주입한 cfg 깊은복사."""
    a = cfg.get("active_swing", {})
    eff = copy.deepcopy(cfg)
    eff.setdefault("strategy", {})
    eff["strategy"]["ma_fast"] = int(a.get("ma_fast", 5))
    eff["strategy"]["ma_slow"] = int(a.get("ma_slow", 20))
    eff["strategy"]["momentum_lookback"] = int(a.get("momentum_lookback", 20))
    eff["strategy"]["max_positions"] = int(a.get("max_positions", 5))
    eff["strategy"]["min_position_value"] = int(a.get("min_position_value", 150000))
    eff.setdefault("risk", {})
    eff["risk"]["trailing_stop"] = float(a.get("trailing_stop", -0.05))
    return eff


def active_exposure(level: int, decision: dict | None, cfg: dict) -> float:
    """레짐 하드천장(floor 미적용) + AI 하향 클램프. RISK-OFF(0) → 0."""
    exp = exposure_ceiling_for_level(level, cfg)
    if decision is not None:
        exp = min(exp, float(decision.get("target_exposure", exp)))
    return max(0.0, exp)


def compute_active_ranked(panel: dict, index_close: pd.Series,
                          decision: dict | None, cfg: dict) -> tuple[list[str], int]:
    """오늘 적격 후보(점수순, veto 제외) + 레짐 레벨. cfg 는 active_cfg 적용본."""
    close_df, elig_df, score_df = compute_signals(panel, cfg)
    last = close_df.index[-1]
    reg = confirmed_regime(index_close.reindex(close_df.index).ffill(), cfg)
    level = int(reg.loc[last])
    ranked = rank_candidates(elig_df.loc[last], score_df.loc[last])
    vetoes = set((decision or {}).get("vetoes", []) or [])
    ranked = [c for c in ranked if c not in vetoes]
    return ranked, level
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_active_swing.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/strategy/active_swing.py tests/test_active_swing.py
git commit -m "feat(active): active-swing signal/exposure helpers (MA5/MA20, regime ceiling)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 4: ActiveSwingStrategy class + propose_targets + register

**Files:**
- Modify: `src/strategy/active_swing.py` (append class + `register(...)`)
- Test: `tests/test_active_swing.py` (append)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_active_swing.py  (append)
from src.strategy.base import StrategyContext, get_strategy
import src.strategy.active_swing  # noqa: F401  (triggers register)


def test_strategy_registered_and_universe():
    s = get_strategy("active_swing")
    cfg = {"universes": {"active": ["005930", "000660"]}}
    assert s.universe(cfg) == ["005930", "000660"]


def test_propose_targets_sizes_and_fills_meta():
    s = get_strategy("active_swing")
    codes = ["005930", "000660", "035420"]
    panel, index_close = _rising_panel(codes)
    eff = active_cfg(CFG)
    ctx = StrategyContext(
        panel=panel, index_close=index_close,
        prices={"005930": 10000, "000660": 9000, "035420": 8000},
        holdings_qty={}, equity=1_000_000.0, cfg=eff, decision=None, today="2026-02-01")
    targets = s.propose_targets(ctx)
    assert targets and all(q >= 1 for q in targets.values())   # 정수주 ≥1
    assert ctx.meta["regime_level"] == compute_active_ranked(panel, index_close, None, eff)[1]
    assert 0.0 <= ctx.meta["exposure"] <= 1.0


def test_propose_targets_empty_when_exposure_zero():
    s = get_strategy("active_swing")
    codes = ["005930"]
    panel, index_close = _rising_panel(codes)
    eff = active_cfg(CFG)
    ctx = StrategyContext(panel=panel, index_close=index_close, prices={"005930": 10000},
                          holdings_qty={}, equity=1_000_000.0, cfg=eff,
                          decision={"target_exposure": 0.0}, today="2026-02-01")
    assert s.propose_targets(ctx) == {}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_active_swing.py -v`
Expected: FAIL with `KeyError: "unknown strategy: 'active_swing'"`

- [ ] **Step 3: Append the class + registration**

```python
# src/strategy/active_swing.py  (append at end)
class ActiveSwingStrategy(Strategy):
    name = "active_swing"

    def universe(self, cfg: dict) -> list[str]:
        return list(cfg.get("universes", {}).get("active", []))

    def effective_cfg(self, cfg: dict) -> dict:
        return active_cfg(cfg)

    def propose_targets(self, ctx: StrategyContext) -> dict[str, int]:
        cfg = ctx.cfg  # 이미 effective_cfg 적용본
        ranked, level = compute_active_ranked(ctx.panel, ctx.index_close, ctx.decision, cfg)
        exp = active_exposure(level, ctx.decision, cfg)
        ctx.meta["regime_level"] = level
        ctx.meta["exposure"] = exp
        if exp <= 0 or not ranked:
            return {}
        weights = (ctx.decision or {}).get("tilts") or None
        return baseline_target_shares(ranked, ctx.prices, exp, ctx.equity, cfg, weights)


register(ActiveSwingStrategy())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_active_swing.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add src/strategy/active_swing.py tests/test_active_swing.py
git commit -m "feat(active): ActiveSwingStrategy.propose_targets + register

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 5: Generic paper sleeve runner

**Files:**
- Create: `src/engine/sleeve.py`
- Test: `tests/test_sleeve.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_sleeve.py
import pandas as pd
import pytest
from src.engine import sleeve


class FakeClient:
    def __init__(self, panel, price):
        self._panel = panel
        self._price = price

    def get_current_price(self, code):
        return {"price": self._price[code], "name": code, "change_rate": 0.0}


def _panel(codes, days=80, base=10000, step=40):
    dates = [f"2026{(1 + i // 28):02d}{(1 + i % 28):02d}" for i in range(days)]
    out = {}
    for k, c in enumerate(codes):
        closes = [base + step * i + k * 5 for i in range(days)]
        out[c] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                               "low": closes, "close": closes, "volume": [1000] * days})
    return out


def test_run_sleeve_buys_in_isolated_scope(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    codes = ["005930", "000660", "069500"]
    panel = _panel(codes)
    price = {"005930": 13000, "000660": 12000, "069500": 30000}

    cfg = {
        "secrets": {"DISCORD_WEBHOOK_URL": ""},
        "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                     "max_positions": 5, "min_position_value": 250000, "etf_code": "069500",
                     "no_trade_band": 0.05},
        "active_swing": {"ma_fast": 5, "ma_slow": 20, "momentum_lookback": 20,
                         "trailing_stop": -0.05, "max_positions": 5, "min_position_value": 150000},
        "risk": {"per_name_cap": 0.35, "stop_loss": -0.20, "trailing_stop": -0.10,
                 "daily_max_loss": -0.03, "max_drawdown": -0.12, "max_sector_exposure": 1.0},
        "regime": {"index_ma_long": 200, "index_ma_mid": 60, "confirm_days": 3,
                   "exposure_ceiling_by_level": {0: 0.0, 1: 0.9, 2: 1.0, 3: 1.0}},
        "universes": {"active": ["005930", "000660"]},
        "universe": [], "sectors": {}, "ops": {"decision_max_age_hours": 12},
        "costs": {"commission": 0.00015, "slippage": 0.001, "tax_sell": 0.0015},
        "guardrails": {"price_max_change_pct": 31.0, "daily_max_orders": 20,
                       "max_order_notional_pct": 0.5},
        "paper_sleeves": [{"name": "active-daily-1m", "strategy": "active_swing",
                           "capital": 1_000_000, "universe": "active"}],
    }
    fake = FakeClient(panel, price)
    monkeypatch.setattr(sleeve, "KISClient", lambda *a, **k: fake)
    monkeypatch.setattr(sleeve, "build_price_panel",
                        lambda client, codes, start, end, **k: {c: panel[c] for c in codes if c in panel})

    snap = sleeve.run_sleeve(cfg, cfg["paper_sleeves"][0])

    assert snap["mode"] == "PAPER:active-daily-1m"
    assert snap["equity"] > 0
    # 격리: 슬리브 전용 경로에 상태/저널 생성
    assert (tmp_path / "state" / "paper" / "active-daily-1m" / "paper_account.json").exists()
    assert (tmp_path / "journal" / "paper" / "active-daily-1m" / "daily.jsonl").exists()
    # 매수가 일어났다면 보유가 생겼고 현금이 자본보다 작아짐
    assert snap["cash"] <= 1_000_000


def test_load_sleeves_returns_configured():
    cfg = {"paper_sleeves": [{"name": "x"}, {"name": "y"}]}
    assert [s["name"] for s in sleeve.load_sleeves(cfg)] == ["x", "y"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_sleeve.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.engine.sleeve'`

- [ ] **Step 3: Write minimal implementation**

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_sleeve.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/engine/sleeve.py tests/test_sleeve.py
git commit -m "feat(sleeve): generic paper sleeve runner reusing hard-rule pipeline

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 6: `paper-run` CLI command

**Files:**
- Modify: `main.py` (add `cmd_paper_run`, register `paper-run` in choices + dispatch, add `--sleeve`/`--all` args)
- Test: `tests/test_cli_paper_run.py` (Create)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_cli_paper_run.py
import main


def test_cmd_paper_run_all_iterates_sleeves(monkeypatch):
    calls = []
    cfg = {"paper_sleeves": [{"name": "a", "strategy": "active_swing"},
                             {"name": "b", "strategy": "active_swing"}]}

    import src.engine.sleeve as sleeve
    monkeypatch.setattr(sleeve, "run_sleeve", lambda c, s: calls.append(s["name"]) or {"equity": 1.0})
    main.cmd_paper_run(cfg, sleeve_name=None, run_all=True)
    assert calls == ["a", "b"]


def test_cmd_paper_run_single_sleeve(monkeypatch):
    calls = []
    cfg = {"paper_sleeves": [{"name": "a", "strategy": "active_swing"},
                             {"name": "b", "strategy": "active_swing"}]}
    import src.engine.sleeve as sleeve
    monkeypatch.setattr(sleeve, "run_sleeve", lambda c, s: calls.append(s["name"]) or {"equity": 1.0})
    main.cmd_paper_run(cfg, sleeve_name="b", run_all=False)
    assert calls == ["b"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cli_paper_run.py -v`
Expected: FAIL with `AttributeError: module 'main' has no attribute 'cmd_paper_run'`

- [ ] **Step 3: Implement in `main.py`**

Add this function after `cmd_guard` (around line 86):

```python
def cmd_paper_run(cfg, sleeve_name=None, run_all=False):
    """모의 슬리브 실행 — 실주문 절대 없음(PaperBroker). --all 또는 --sleeve NAME."""
    from src.engine.sleeve import load_sleeves, run_sleeve
    from src.engine.trader import safe_run
    from src.notify.discord import Notifier
    sleeves = load_sleeves(cfg)
    if not sleeves:
        print("paper_sleeves 설정이 없습니다 (config.yaml).")
        return
    if not run_all:
        if sleeve_name is None:
            sleeve_name = sleeves[0]["name"]
        sleeves = [s for s in sleeves if s["name"] == sleeve_name]
        if not sleeves:
            print(f"슬리브 '{sleeve_name}' 없음. 사용가능: {[s['name'] for s in load_sleeves(cfg)]}")
            sys.exit(2)
    notifier = Notifier(cfg.get("secrets", {}).get("DISCORD_WEBHOOK_URL", ""))
    for s in sleeves:
        snap = safe_run(lambda s=s: run_sleeve(cfg, s), notifier, f"PAPER:{s['name']}")
        if snap:
            logger.info("[paper-run] %s 평가액 %s원", s["name"], f"{snap['equity']:,.0f}")
```

Change the `mode` choices (line ~130-131) to include `paper-run` and `compare`:

```python
    ap.add_argument("mode", choices=["status", "plan", "dryrun", "live", "guard",
                                     "backtest", "collect", "decide", "review", "brief",
                                     "paper-run", "compare"])
```

Add args after the `--news` arg (line ~140):

```python
    ap.add_argument("--sleeve", type=str, help="paper-run: 실행할 슬리브 이름")
    ap.add_argument("--all", action="store_true", help="paper-run: 모든 슬리브 실행")
```

Add dispatch in `main()` after the `decide` branch (line ~165):

```python
    elif args.mode == "paper-run":
        cmd_paper_run(cfg, sleeve_name=args.sleeve, run_all=args.all)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cli_paper_run.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_cli_paper_run.py
git commit -m "feat(cli): paper-run command (--sleeve/--all)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 7: `compare` report module

**Files:**
- Create: `src/engine/compare.py`
- Test: `tests/test_compare.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_compare.py
import json
from pathlib import Path
from src.engine import compare


def test_series_metrics_basic():
    series = [("2026-06-01", 1000.0), ("2026-06-02", 1100.0),
              ("2026-06-03", 990.0), ("2026-06-04", 1045.0)]
    m = compare.series_metrics(series)
    assert round(m["cum_return"], 4) == round(1045.0 / 1000.0 - 1, 4)
    assert m["mdd"] < 0                      # 1100→990 낙폭 존재
    assert m["days"] == 4
    assert isinstance(m["sharpe"], float)


def test_series_metrics_handles_short_series():
    assert compare.series_metrics([])["cum_return"] == 0.0
    assert compare.series_metrics([("2026-06-01", 1000.0)])["days"] == 1


def test_build_compare_includes_live_and_sleeves(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 실돈(루트) 저널
    (tmp_path / "journal").mkdir()
    with open(tmp_path / "journal" / "daily.jsonl", "w", encoding="utf-8") as f:
        for ts, eq in [("2026-06-01T09:00:00", 1_000_000), ("2026-06-02T09:00:00", 1_010_000)]:
            f.write(json.dumps({"ts": ts, "equity": eq}) + "\n")
    # 슬리브 저널
    sdir = tmp_path / "journal" / "paper" / "active-daily-1m"
    sdir.mkdir(parents=True)
    with open(sdir / "daily.jsonl", "w", encoding="utf-8") as f:
        for ts, eq in [("2026-06-01T09:00:00", 1_000_000), ("2026-06-02T09:00:00", 1_025_000)]:
            f.write(json.dumps({"ts": ts, "equity": eq}) + "\n")

    cfg = {"paper_sleeves": [{"name": "active-daily-1m"}],
           "backtest": {"benchmark": "069500"}}
    monkeypatch.setattr(compare, "benchmark_cum", lambda start, end, code="069500": 0.012)
    text = compare.build_compare(cfg)
    assert "실돈(LIVE)" in text
    assert "active-daily-1m" in text
    assert "KODEX200" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_compare.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.engine.compare'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/engine/compare.py
"""비교 리포트 — 실돈(루트) vs 각 paper 슬리브 vs KODEX200.

각 저널 daily.jsonl 의 평가액 시계열에서 누적수익·MDD·일간 샤프를 계산하고,
trades.csv 로 체결수·승률을 더한다. 벤치마크는 캐시된 069500 일봉으로 산출.
순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

import math
from pathlib import Path

from src.engine.review import _read_daily, _read_trades, realized_trades, summarize
from src.data.history import load_cached


def equity_series(daily: list[dict]) -> list[tuple[str, float]]:
    out = []
    for r in daily:
        eq = r.get("equity")
        ts = str(r.get("ts", ""))[:10]
        if isinstance(eq, (int, float)) and ts:
            out.append((ts, float(eq)))
    return out


def series_metrics(series: list[tuple[str, float]]) -> dict:
    if len(series) < 2:
        return {"days": len(series), "cum_return": 0.0, "mdd": 0.0, "sharpe": 0.0,
                "equity_end": series[-1][1] if series else 0.0}
    eqs = [v for _, v in series]
    rets = [eqs[i] / eqs[i - 1] - 1 for i in range(1, len(eqs)) if eqs[i - 1] > 0]
    cum = eqs[-1] / eqs[0] - 1
    peak, mdd = eqs[0], 0.0
    for v in eqs:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    if rets:
        mean = sum(rets) / len(rets)
        var = sum((x - mean) ** 2 for x in rets) / len(rets)
        std = math.sqrt(var)
        sharpe = mean / std * math.sqrt(252) if std > 0 else 0.0
    else:
        sharpe = 0.0
    return {"days": len(series), "cum_return": cum, "mdd": mdd, "sharpe": sharpe,
            "equity_end": eqs[-1]}


def benchmark_cum(start: str, end: str, code: str = "069500") -> float | None:
    df = load_cached(code)
    if df is None or df.empty:
        return None
    s, e = start.replace("-", ""), end.replace("-", "")
    sub = df[(df["date"] >= s) & (df["date"] <= e)].sort_values("date")
    if len(sub) < 2:
        return None
    c = sub["close"].astype(float).tolist()
    return c[-1] / c[0] - 1


def _row(label: str, daily_path: Path, trades_path: Path) -> dict:
    series = equity_series(_read_daily(daily_path))
    m = series_metrics(series)
    closed = realized_trades([{"code": t["code"], "side": t["side"],
                               "qty": t["qty"], "price": t["price"]}
                              for t in _read_trades(trades_path)])
    s = summarize(closed)
    m.update({"label": label, "win_rate": s["win_rate"], "n_closed": s["n_closed"],
              "span": (series[0][0], series[-1][0]) if series else None})
    return m


def build_compare(cfg: dict) -> str:
    rows = [_row("실돈(LIVE)", Path("journal/daily.jsonl"), Path("journal/trades.csv"))]
    for sl in cfg.get("paper_sleeves", []):
        d = Path("journal/paper") / sl["name"]
        rows.append(_row(sl["name"], d / "daily.jsonl", d / "trades.csv"))

    lines = ["# 비교 리포트 — 실돈 vs 액티브 슬리브 vs 벤치마크", ""]
    lines.append(f"{'전략':<18}{'일수':>5}{'누적%':>9}{'MDD%':>8}{'샤프':>7}{'승률%':>7}{'평가액':>13}")
    lines.append("-" * 70)
    span = None
    for m in rows:
        if m.get("span"):
            span = m["span"]
        lines.append(f"{m['label']:<18}{m['days']:>5}{m['cum_return']*100:>8.1f}"
                     f"{m['mdd']*100:>8.1f}{m['sharpe']:>7.2f}{m['win_rate']*100:>7.0f}"
                     f"{m['equity_end']:>13,.0f}")
    bench = cfg.get("backtest", {}).get("benchmark", "069500")
    if span:
        bc = benchmark_cum(span[0], span[1], bench)
        if bc is not None:
            lines.append(f"{'KODEX200(벤치)':<18}{'':>5}{bc*100:>8.1f}{'':>8}{'':>7}{'':>7}{'':>13}")
        else:
            lines.append(f"KODEX200(벤치): 캐시 데이터 없음 (먼저 backtest/collect 로 069500 수집)")
    return "\n".join(lines)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_compare.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/engine/compare.py tests/test_compare.py
git commit -m "feat(compare): live vs paper-sleeves vs benchmark report

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 8: `compare` CLI command

**Files:**
- Modify: `main.py` (add `cmd_compare` + dispatch; `compare` already added to choices in Task 6)
- Test: `tests/test_cli_compare.py` (Create)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_cli_compare.py
import main


def test_cmd_compare_prints_report(monkeypatch, capsys):
    import src.engine.compare as compare
    monkeypatch.setattr(compare, "build_compare", lambda cfg: "REPORT-BODY-XYZ")
    main.cmd_compare({"paper_sleeves": []})
    assert "REPORT-BODY-XYZ" in capsys.readouterr().out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cli_compare.py -v`
Expected: FAIL with `AttributeError: module 'main' has no attribute 'cmd_compare'`

- [ ] **Step 3: Implement in `main.py`**

Add after `cmd_paper_run`:

```python
def cmd_compare(cfg):
    from src.engine.compare import build_compare
    print("\n" + build_compare(cfg) + "\n")
```

Add dispatch in `main()` after the `paper-run` branch:

```python
    elif args.mode == "compare":
        cmd_compare(cfg)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cli_compare.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_cli_compare.py
git commit -m "feat(cli): compare command

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 9: Active-universe screening tool

**Files:**
- Create: `scripts/screen_active_universe.py`
- Test: `tests/test_screen_active.py`

This is an **operational tool** (run by the operator to refine `universes.active`, then the codes are pinned into `config.yaml` by hand). It must not hardcode a final list. It ranks candidate codes by liquidity (avg turnover = close×volume), keeps a moderate-volatility band, and filters for price affordability at a target capital.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_screen_active.py
import pandas as pd
from scripts import screen_active_universe as scr


def _df(closes, vols):
    n = len(closes)
    dates = [f"202604{i+1:02d}" for i in range(n)]
    return pd.DataFrame({"date": dates, "open": closes, "high": closes,
                         "low": closes, "close": closes, "volume": vols})


def test_score_candidates_ranks_by_turnover_and_filters_price():
    panel = {
        "AAA": _df([1000] * 60, [100000] * 60),    # 저가·고유동성 → 통과, 매수가능
        "BBB": _df([500000] * 60, [10] * 60),       # 초고가 → 100만으로 1주도 부담 → 탈락(affordability)
        "CCC": _df([2000] * 60, [50000] * 60),
    }
    ranked = scr.score_candidates(panel, capital=1_000_000, max_names=10)
    codes = [r["code"] for r in ranked]
    assert "AAA" in codes and "CCC" in codes
    assert "BBB" not in codes
    # 유동성 높은 AAA 가 CCC 보다 앞
    assert codes.index("AAA") < codes.index("CCC")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_screen_active.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.screen_active_universe'`

- [ ] **Step 3: Write minimal implementation**

```python
# scripts/screen_active_universe.py
"""액티브 유니버스 스크리너(운영 도구).

후보 코드(기본=config universe + universes.active)를 KIS 일봉으로 가져와
유동성(평균 거래대금)·변동성·매수가능성으로 랭킹 → universes.active YAML 출력.
출력 결과를 검토 후 config.yaml 에 손으로 핀(스펙: 코드 하드코딩 금지).

사용: python scripts/screen_active_universe.py [--capital 1000000] [--max 40]
"""
from __future__ import annotations

import argparse
import datetime as dt

import pandas as pd

LOOKBACK_DAYS = 60


def score_candidates(panel: dict[str, pd.DataFrame], capital: float,
                     max_names: int) -> list[dict]:
    """{code: 일봉}에서 affordability 통과분을 유동성순으로 랭킹."""
    rows = []
    for code, df in panel.items():
        if df is None or len(df) < 20:
            continue
        d = df.sort_values("date").tail(LOOKBACK_DAYS)
        close = d["close"].astype(float)
        vol = d["volume"].astype(float)
        turnover = float((close * vol).mean())          # 평균 거래대금
        daily_ret = close.pct_change().dropna()
        volat = float(daily_ret.std()) if len(daily_ret) else 0.0
        last_price = float(close.iloc[-1])
        if last_price <= 0:
            continue
        # affordability: 자본의 25%로 최소 1주 살 수 있어야(소수정예 분산 가능)
        if last_price > capital * 0.25:
            continue
        rows.append({"code": code, "turnover": turnover, "volatility": volat,
                     "price": last_price})
    rows.sort(key=lambda r: r["turnover"], reverse=True)
    return rows[:max_names]


def _fetch_panel(codes: list[str]) -> dict[str, pd.DataFrame]:
    from src.kis.client import KISClient, load_config
    from src.data.history import build_price_panel
    cfg = load_config("config")
    client = KISClient(cfg["secrets"], enable_orders=False)
    end = dt.datetime.now().strftime("%Y%m%d")
    start = (dt.datetime.now() - dt.timedelta(days=180)).strftime("%Y%m%d")
    return build_price_panel(client, codes, start, end)


def main():
    from src.kis.client import load_config
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=1_000_000)
    ap.add_argument("--max", type=int, default=40)
    args = ap.parse_args()
    cfg = load_config("config")
    codes = sorted({u["code"] for u in cfg.get("universe", [])}
                   | set(cfg.get("universes", {}).get("active", [])))
    panel = _fetch_panel(codes)
    ranked = score_candidates(panel, args.capital, args.max)
    print("# scripts/screen_active_universe.py 결과 — 검토 후 config.yaml universes.active 에 핀")
    print("universes:")
    print("  active:")
    for r in ranked:
        print(f'    - "{r["code"]}"   # 가격 {r["price"]:,.0f} 변동성 {r["volatility"]*100:.1f}% '
              f'거래대금 {r["turnover"]:,.0f}')


if __name__ == "__main__":
    main()
```

Note: ensure `scripts/__init__.py` exists so `from scripts import ...` works in tests. If missing:

```bash
test -f scripts/__init__.py || touch scripts/__init__.py
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_screen_active.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add scripts/screen_active_universe.py tests/test_screen_active.py scripts/__init__.py
git commit -m "feat(screen): active-universe screening tool (liquidity/vol/affordability)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 10: Full regression + docs touch

**Files:**
- Modify: `docs/RUN_GUIDE.md` (add paper-run/compare to command reference + a short "병행 실험" note)

- [ ] **Step 1: Run the full test suite (regression — invariant #2)**

Run: `python -m pytest -q`
Expected: PASS — all existing tests (smoke, sizing, exits, ranking, regime, baseline, backtest) still green, plus the new ones. If any existing test fails, STOP and fix — Plan 1A must not change live behavior.

- [ ] **Step 2: Manual smoke (no network needed for unit paths)**

Run: `python main.py compare`
Expected: prints the compare table (sleeves likely show 0 days until paper-run has run a few times). No crash.

- [ ] **Step 3: Update RUN_GUIDE command table**

In `docs/RUN_GUIDE.md` §3 (명령어 레퍼런스 table), add two rows after the `dryrun`/`guard` row:

```markdown
| `paper-run --all` | 모의 액티브 슬리브 실행(실험) — **state/paper·journal/paper에 격리** | ❌ |
| `compare` | 실돈 vs 액티브 슬리브 vs KODEX200 성과 비교표 | ❌ |
```

And add a one-line note under §0 or §5:

```markdown
- **병행 실험(paper)**: `paper-run`이 액티브 전략을 모의로 돌려 `journal/paper/<슬리브>/`에 기록. 실돈과 완전 격리, 실주문 0. `compare`로 매일 비교.
```

- [ ] **Step 4: Commit**

```bash
git add docs/RUN_GUIDE.md
git commit -m "docs: RUN_GUIDE — paper-run/compare commands + parallel experiment note

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Self-Review (completed during authoring)

**1. Spec coverage (§ → task):**
- §3-1 Strategy interface → Task 1 (note: `TrendSwingStrategy` migration deliberately deferred for invariant-#2 safety; documented above).
- §3-2 shared pipeline (check_exits/risk/plan_orders/_guarded_execute applied to paper) → Task 5 (`run_sleeve` reuses them).
- §3-3 named sleeves (`state.set_scope("paper/<name>")`, per-sleeve Journal, config block) → Tasks 2 + 5.
- §3-4 `paper-run` + `compare` commands → Tasks 6, 7, 8. (`daily-report` belongs to Plan 1B.)
- §4 / §4-2 active-swing rules (MA5/MA20, 20d momentum, trailing −5%, daily, 1m/5m sleeves) → Tasks 2, 3, 4, 5. "MA5 break → sell" is realized automatically: a held name dropping below MA5 becomes ineligible → not in `ranked` → target 0 → sold by `plan_orders` (daily, no gate). Trailing −5% via `active_swing.trailing_stop` injected into `risk` by `effective_cfg` and honored by `check_exits` in `run_sleeve`.
- §4-1 dedicated active universe (no spec hardcode; screening tool + config pin) → Task 9 + Task 2 seed list.
- §4-3 NXT out of Phase 1 → respected (paper uses current price; no NXT routing).
- §5-1 pre-backtest of active rules → see "Open item" below (handled in Plan 1A follow-up Task or Plan 1B validation).
- §6-1 per-sleeve journal + compare/dashboard → Tasks 5, 7 (dashboard tab is read-only consumption of the same `journal/paper/*` files; minimal, deferred to Plan 1B §6 work).
- §7 invariants: #2 (live unchanged → `run_once` untouched, full regression in Task 10), #3 (hard rules on all sleeves → Task 5), #4 (`paper-run` structurally can't order → `PaperBroker` + `enable_orders=False` in Task 5/6).

**Open item (carried):** §5-1 "pre-backtest of the active ruleset via `scripts/bt_experiments.py`" is a validation activity, not new product code. It is captured as **Task B0 in Plan 1B** (run active-param backtest + record expectations) so it sits with the other measurement/observability work. Flagged here so it is not lost.

**2. Placeholder scan:** none — every code/test step contains complete content.

**3. Type consistency:** `Strategy.effective_cfg`/`universe`/`propose_targets`, `StrategyContext(... meta)`, `get_strategy`, `run_sleeve(cfg, sleeve)`, `load_sleeves`, `series_metrics`/`benchmark_cum`/`build_compare`, `score_candidates(panel, capital, max_names)` are referenced consistently across tasks and tests.
