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
