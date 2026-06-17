# tests/test_active_swing.py
import pandas as pd
from src.strategy.active_swing import active_cfg, active_exposure, compute_active_ranked

CFG = {
    "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                 "max_positions": 5, "min_position_value": 250000, "etf_code": "069500"},
    "risk": {"trailing_stop": -0.10, "per_name_cap": 0.35},
    "active_swing": {"ma_fast": 5, "ma_slow": 20, "momentum_lookback": 20,
                     "trailing_stop": -0.05, "max_positions": 5, "min_position_value": 150000},
    # 레짐 MA를 짧게: 80일 픽스처는 200일 워밍업을 못 채워 레짐 0이 되므로
    # 테스트에서만 짧은 윈도우로 양(+)의 레짐을 만든다(운영 cfg는 200/60 유지).
    "regime": {"index_ma_long": 20, "index_ma_mid": 10, "confirm_days": 3,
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
