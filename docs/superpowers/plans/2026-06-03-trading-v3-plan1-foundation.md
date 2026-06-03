# Trading v3 — Plan 1: 기반 + 전략 엔진 코어 (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 외부 API 없이 단위테스트로 검증되는 "소수정예 사이징 · 손절/트레일링 · 종목 랭킹" 순수 모듈과 테스트 인프라·정리·config v3를 만들어, 이후 plan(백테스트·AI·실행)의 토대를 세운다.

**Architecture:** 의사결정 1차 함수들(랭킹·사이징·청산)을 외부 의존 없는 순수 함수로 분리해 `src/portfolio/`, `src/strategy/`, `src/risk/`에 둔다. 실 트레이더/백테스트 결선(wiring)은 Plan 2에서.

**Tech Stack:** Python 3, pandas, numpy, pytest.

> **Plan 시리즈**: Plan 1 기반·전략코어(본문) → Plan 2 백테스트·레짐 floor/ceiling·엔진 결선 → Plan 3 AI 오버레이(decision v2·flows·collect·Cowork) → Plan 4 실행·안전(guard·가드레일·스케줄러) → Plan 5 저널·리뷰·문서. 스펙: [2026-06-03-trading-system-v3-redesign-design.md](../specs/2026-06-03-trading-system-v3-redesign-design.md).

---

### Task 1: 테스트 인프라

**Files:**
- Create: `pytest.ini`
- Create: `tests/conftest.py`
- Create: `tests/test_smoke.py`

- [ ] **Step 1: pytest 설정 작성**

`pytest.ini`:
```ini
[pytest]
testpaths = tests
python_files = test_*.py
addopts = -q
```

- [ ] **Step 2: 공용 픽스처 작성**

`tests/conftest.py`:
```python
"""공용 픽스처 — 합성 데이터 + config (외부 API 불필요)."""
import pandas as pd
import pytest


@pytest.fixture
def cfg():
    return {
        "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                     "max_positions": 5, "min_position_value": 250000,
                     "rebalance_days": 10, "no_trade_band": 0.05},
        "risk": {"per_name_cap": 0.35, "stop_loss": -0.07, "trailing_stop": -0.10,
                 "daily_max_loss": -0.03, "max_drawdown": -0.12},
        "regime": {"index_ma_long": 200, "index_ma_mid": 60, "confirm_days": 3,
                   "exposure_floor_by_level": {0: 0.0, 1: 0.35, 2: 0.55, 3: 0.85},
                   "exposure_ceiling_by_level": {0: 0.0, 1: 0.55, 2: 0.85, 3: 1.0}},
    }


@pytest.fixture
def rising_close():
    """160봉 상승 시리즈(모멘텀 양수·MA 위)."""
    return pd.Series([100 + i for i in range(160)], dtype=float)
```

- [ ] **Step 3: 스모크 테스트 작성**

`tests/test_smoke.py`:
```python
def test_src_importable():
    import src  # noqa: F401
    assert True
```

- [ ] **Step 4: 실행해 통과 확인**

Run: `python -m pytest tests/test_smoke.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: 커밋**

```bash
git add pytest.ini tests/conftest.py tests/test_smoke.py
git commit -m "test: add pytest infra and shared fixtures"
```

---

### Task 2: 레거시 v1 코드 정리

**Files:**
- Delete: `legacy_main_v1.py`, `api/`, `strategy/`(루트), `risk/`(루트), `utils/`(루트), `notification/`(루트)

- [ ] **Step 1: 레거시 외 참조 없음 확인**

Run:
```bash
grep -rn -E "^(from|import) (api|strategy|risk|utils|notification)\b" --include=*.py . | grep -v "^./src/" | grep -v "legacy_main_v1.py" | grep -v "^./tests/"
```
Expected: 출력 없음 (= src/ 는 `src.xxx`만 쓰고, 루트 레거시 패키지를 참조하는 건 `legacy_main_v1.py` 뿐).

- [ ] **Step 2: 레거시 제거**

Run:
```bash
git rm -r legacy_main_v1.py api strategy risk utils notification
```
(주의: `src/strategy src/risk src/utils`는 건드리지 않는다 — 위는 루트 경로만.)

- [ ] **Step 3: 앱·테스트 정상 동작 확인**

Run: `python -c "import src.kis.client, src.engine.planner, src.engine.trader" && python -m pytest -q`
Expected: import 에러 없음, 테스트 PASS.

- [ ] **Step 4: 커밋**

```bash
git add -A
git commit -m "chore: remove legacy v1 code (root api/strategy/risk/utils/notification, legacy_main_v1)"
```

---

### Task 3: config.yaml v3 정비

**Files:**
- Modify: `config/config.yaml`

- [ ] **Step 1: config 갱신**

`config/config.yaml`의 `strategy:` / `regime:` / `risk:` 블록을 아래로 교체(나머지 universe·costs·backtest·order·ops 블록은 유지하되 `backtest.start`만 `"2020-01-01"`로):
```yaml
# --- 전략(stock_momentum) 파라미터 ---
strategy:
  mode: "stock_momentum"     # 주력: 대형주 20종 추세+레짐 (ETF 제외)
  etf_code: "069500"         # 벤치마크 전용(거래 안 함)
  ma_fast: 20
  ma_slow: 60
  momentum_lookback: 120
  max_positions: 5           # 동시 보유 천장(자본 충분 시)
  min_position_value: 250000 # 소수정예: 종목당 최소 포지션(원) → N 자동조정
  rebalance_days: 10
  no_trade_band: 0.05

# --- 레짐(시장 국면) 파라미터 ---
regime:
  index_ma_long: 200
  index_ma_mid: 60
  confirm_days: 3
  exposure_floor_by_level:   # baseline 노출(보수 기준)
    0: 0.0
    1: 0.35
    2: 0.55
    3: 0.85
  exposure_ceiling_by_level: # 하드 천장(AI도 불가침)
    0: 0.0
    1: 0.55
    2: 0.85
    3: 1.0

# --- 리스크 하드 룰 ---
risk:
  per_name_cap: 0.35
  stop_loss: -0.07           # 고정손절(진입가 대비)
  trailing_stop: -0.10       # 트레일링(고점 대비)
  daily_max_loss: -0.03
  max_drawdown: -0.12
```
그리고 기존 `exposure_by_level`, `etf_max_exposure`, `min_trade_value` 키는 삭제(대체됨/미사용).

- [ ] **Step 2: 로드 검증**

Run:
```bash
python -c "import yaml; c=yaml.safe_load(open('config/config.yaml')); assert c['strategy']['mode']=='stock_momentum'; assert c['regime']['exposure_ceiling_by_level'][1]==0.55; assert c['strategy']['min_position_value']==250000; print('config OK')"
```
Expected: `config OK`

- [ ] **Step 3: 커밋**

```bash
git add config/config.yaml
git commit -m "config: switch to stock_momentum, add regime floor/ceiling and sizing params"
```

---

### Task 4: 소수정예 사이징 모듈

**Files:**
- Create: `src/portfolio/__init__.py` (빈 파일)
- Create: `src/portfolio/sizing.py`
- Test: `tests/test_sizing.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_sizing.py`:
```python
from src.portfolio.sizing import target_position_count, size_positions


def test_count_scales_with_capital():
    assert target_position_count(1_000_000, 250_000, 5) == 4
    assert target_position_count(5_000_000, 250_000, 5) == 5   # 천장
    assert target_position_count(200_000, 250_000, 5) == 1     # 최소 1
    assert target_position_count(0, 250_000, 5) == 0


def test_unaffordable_top_name_skipped():
    ranked = ["005930", "034220"]                       # 비싼주, 싼주
    prices = {"005930": 360_500, "034220": 16_690}
    got = size_positions(ranked, prices, investable=500_000, n=2,
                         per_name_cap=0.35, equity=1_000_000)
    assert "005930" not in got                          # 250k 예산으론 1주도 못 삼
    assert got["034220"] == 14                          # 250000 // 16690
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_sizing.py -v`
Expected: FAIL (ModuleNotFoundError: src.portfolio.sizing)

- [ ] **Step 3: 구현**

`src/portfolio/__init__.py`: (빈 파일)

`src/portfolio/sizing.py`:
```python
"""소수정예 포지션 사이징 — 정수주 + 매수가능 필터 + 자본별 N 자동조정.
순수 함수(외부 의존 없음) → 단위테스트 용이.
"""
from __future__ import annotations


def target_position_count(investable: float, min_position_value: float,
                          max_positions: int) -> int:
    """투자가능액으로 동시 보유할 목표 종목수. 자본↑ → N↑(천장 max_positions)."""
    if investable <= 0:
        return 0
    n = int(investable // min_position_value)
    return max(1, min(n, max_positions))


def size_positions(ranked_codes: list[str], prices: dict[str, int],
                   investable: float, n: int, per_name_cap: float,
                   equity: float) -> dict[str, int]:
    """점수 상위순(ranked_codes)으로 최대 n종을 정수주 배정.
    종목당 예산으로 1주도 못 사면 건너뛰고 다음 순위가 승계."""
    if n <= 0 or investable <= 0:
        return {}
    budget = min(investable / n, per_name_cap * equity)
    out: dict[str, int] = {}
    for code in ranked_codes:
        if len(out) >= n:
            break
        p = prices.get(code, 0)
        if p <= 0:
            continue
        shares = int(budget // p)
        if shares < 1:
            continue
        out[code] = shares
    return out
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_sizing.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: 커밋**

```bash
git add src/portfolio/__init__.py src/portfolio/sizing.py tests/test_sizing.py
git commit -m "feat: small-capital integer position sizing with affordability filter"
```

---

### Task 5: 손절·트레일링 청산 점검

**Files:**
- Modify: `src/risk/manager.py` (함수 추가, 기존 `evaluate()`는 유지)
- Test: `tests/test_exits.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_exits.py`:
```python
from src.risk.manager import check_exits


def test_fixed_stop_triggers(cfg):
    holdings = {"A": {"avg_price": 100, "qty": 10}}
    out = check_exits(holdings, {"A": 92}, cfg, peaks={})   # -8% <= -7%
    assert "A" in out and "손절" in out["A"]


def test_trailing_stop_triggers(cfg):
    holdings = {"A": {"avg_price": 100, "qty": 10}}
    out = check_exits(holdings, {"A": 116}, cfg, peaks={"A": 130})  # 116/130-1=-10.8%
    assert "A" in out and "트레일링" in out["A"]


def test_no_exit_when_in_profit(cfg):
    holdings = {"A": {"avg_price": 100, "qty": 10}}
    assert check_exits(holdings, {"A": 105}, cfg, peaks={}) == {}
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_exits.py -v`
Expected: FAIL (ImportError: cannot import name 'check_exits')

- [ ] **Step 3: 구현 — `src/risk/manager.py` 끝에 추가**

```python
def check_exits(holdings: dict, prices: dict, cfg: dict, peaks: dict) -> dict:
    """보유종목 손절·트레일링 점검. peaks(종목별 고점가 dict)를 in-place 갱신.
    반환 {code: reason} = 전량매도 대상."""
    rcfg = cfg.get("risk", {})
    stop = float(rcfg.get("stop_loss", -0.07))
    trail = float(rcfg.get("trailing_stop", -0.10))
    to_sell: dict[str, str] = {}
    for code, h in holdings.items():
        p = prices.get(code)
        avg = float(h.get("avg_price", 0))
        if not p or avg <= 0:
            continue
        peak = max(float(peaks.get(code, avg)), float(p))
        peaks[code] = peak
        from_entry = p / avg - 1
        from_peak = p / peak - 1
        if from_entry <= stop:
            to_sell[code] = f"고정손절 {from_entry:.1%}"
        elif from_peak <= trail:
            to_sell[code] = f"트레일링 {from_peak:.1%}"
    return to_sell
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_exits.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: 커밋**

```bash
git add src/risk/manager.py tests/test_exits.py
git commit -m "feat: implement fixed stop and trailing stop exit checks"
```

---

### Task 6: 종목 랭킹 함수

**Files:**
- Modify: `src/strategy/trend_swing.py` (함수 추가)
- Test: `tests/test_ranking.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_ranking.py`:
```python
import pandas as pd
from src.strategy.trend_swing import rank_candidates


def test_rank_orders_by_score_and_filters_ineligible():
    elig = pd.Series({"A": True, "B": True, "C": False})
    score = pd.Series({"A": 0.1, "B": 0.5, "C": 0.9})
    assert rank_candidates(elig, score) == ["B", "A"]   # C 부적격, B>A


def test_rank_drops_nan_scores():
    elig = pd.Series({"A": True, "B": True})
    score = pd.Series({"A": float("nan"), "B": 0.2})
    assert rank_candidates(elig, score) == ["B"]
```

- [ ] **Step 2: 실패 확인**

Run: `python -m pytest tests/test_ranking.py -v`
Expected: FAIL (ImportError: cannot import name 'rank_candidates')

- [ ] **Step 3: 구현 — `src/strategy/trend_swing.py` 끝에 추가**

```python
def rank_candidates(elig_row: pd.Series, score_row: pd.Series) -> list[str]:
    """적격(elig True) & score 유효 종목을 점수 내림차순 코드 리스트로 반환."""
    cands = [c for c in elig_row.index
             if bool(elig_row[c]) and pd.notna(score_row[c])]
    cands.sort(key=lambda c: score_row[c], reverse=True)
    return cands
```

- [ ] **Step 4: 통과 확인**

Run: `python -m pytest tests/test_ranking.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: 커밋**

```bash
git add src/strategy/trend_swing.py tests/test_ranking.py
git commit -m "feat: add rank_candidates for momentum ordering"
```

---

### Task 7: 전체 테스트 그린 확인

- [ ] **Step 1: 전체 테스트 실행**

Run: `python -m pytest -q`
Expected: all PASS (스모크 1 + 사이징 2 + 청산 3 + 랭킹 2 = 8 passed)

- [ ] **Step 2: 앱 import 무결성 확인**

Run: `python -c "import main, src.engine.trader, src.engine.planner, src.portfolio.sizing, src.risk.manager, src.strategy.trend_swing; print('imports OK')"`
Expected: `imports OK`

---

## 다음 (Plan 2 예고 — 본 plan 범위 아님)
- 레짐 `floor/ceiling` 적용(`regime.py`), `planner`·`trader`가 `rank_candidates`+`size_positions`+`check_exits` 사용하도록 결선, 백테스트 2020+·손절 반영·리밸런스 정렬, baseline 리포트.

## Self-Review 메모
- 스펙 커버리지: 소수정예 사이징(§3-3)·손절/트레일링(§3-4)·랭킹(§3-2)·정리(§8)·config(레짐 floor/ceiling §4) → Task 4/5/6/2/3 대응. 백테스트·AI·실행은 Plan 2~4로 분리(의존 순서).
- 플레이스홀더: 없음(모든 step에 실제 코드/명령/기대출력).
- 타입 일관성: `check_exits(holdings, prices, cfg, peaks)`, `size_positions(ranked_codes, prices, investable, n, per_name_cap, equity)`, `target_position_count(investable, min_position_value, max_positions)`, `rank_candidates(elig_row, score_row)` — 본문 전체에서 동일 시그니처 사용.
