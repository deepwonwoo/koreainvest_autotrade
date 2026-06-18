# tests/test_bt_active.py
from scripts import bt_active


def test_active_backtest_cfg_overrides_without_mutating_input():
    cfg = {
        "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                     "rebalance_days": 20, "min_position_value": 250000, "etf_code": "069500"},
        "risk": {"trailing_stop": -0.10, "stop_loss": -0.20},
        "regime": {"exposure_floor_by_level": {0: 0.0, 1: 0.7, 2: 1.0, 3: 1.0}},
        "active_swing": {"trailing_stop": -0.05, "min_position_value": 150000},
    }
    c = bt_active.active_backtest_cfg(cfg)
    assert c["strategy"]["ma_fast"] == 5 and c["strategy"]["ma_slow"] == 20
    assert c["strategy"]["momentum_lookback"] == 20
    assert c["strategy"]["rebalance_days"] == 1            # daily
    assert c["strategy"]["min_position_value"] == 150000
    assert c["risk"]["trailing_stop"] == -0.05
    # 입력 불변
    assert cfg["strategy"]["ma_fast"] == 20 and cfg["risk"]["trailing_stop"] == -0.10
