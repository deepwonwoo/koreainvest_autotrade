import pandas as pd
from src.backtest.engine import run_backtest


def _panel(closes_by_code, start="20200101"):
    out = {}
    for code, closes in closes_by_code.items():
        n = len(closes)
        base = pd.Timestamp(start)
        dates = [(base + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(n)]
        out[code] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                                  "low": closes, "close": closes, "volume": [1] * n})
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
