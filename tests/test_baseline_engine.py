import pandas as pd
from src.engine.baseline import build_baseline, plan_orders


def _panel(prices_by_code):
    out = {}
    for code, closes in prices_by_code.items():
        n = len(closes)
        dates = [f"2020{1 + i // 28:02d}{1 + i % 28:02d}" for i in range(n)]
        out[code] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                                  "low": closes, "close": closes, "volume": [1] * n})
    return out


def test_build_baseline_picks_uptrend(cfg):
    up = [100 + i for i in range(210)]          # 강한 상승 → 적격
    down = [300 - i * 0.5 for i in range(210)]  # 하락 → 부적격
    panel = _panel({"UP": up, "DOWN": down})
    index_close = pd.Series(up, index=panel["UP"]["date"])
    b = build_baseline(panel, index_close, cfg)
    assert b["level"] >= 1 and b["exposure"] > 0
    assert b["ranked"][0] == "UP" and "DOWN" not in b["ranked"]
    assert "scores" in b and b["scores"][b["ranked"][0]] >= 0


def test_plan_orders_buy_sell_and_band():
    holdings = {"A": 10, "B": 5}
    targets = {"A": 10, "C": 3}                 # A 유지, B 청산, C 신규
    prices = {"A": 100, "B": 100, "C": 100}
    orders = plan_orders(holdings, targets, prices, equity=10000, band=0.05)
    assert ("SELL", "B", 5) in orders
    assert ("BUY", "C", 3) in orders
    assert all(o[1] != "A" for o in orders)     # A 변화 없음


def test_plan_orders_force_sell():
    orders = plan_orders({"A": 10}, {"A": 10}, {"A": 100}, 10000, 0.05,
                         force_sell={"A": "손절"})
    assert ("SELL", "A", 10) in orders
