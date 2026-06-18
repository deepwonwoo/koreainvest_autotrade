from src.engine.collect import aggregate_breadth


def test_aggregate_breadth_counts():
    stocks = {
        "A": {"above_ma20": True, "above_ma60": True, "mom_pct": 5.0,
              "flows": {"foreign_trend": "buy"}},
        "B": {"above_ma20": True, "above_ma60": False, "mom_pct": -1.0,
              "flows": {"foreign_trend": "sell"}},
        "C": {"above_ma20": False, "above_ma60": False, "mom_pct": 2.0, "flows": {}},
    }
    b = aggregate_breadth(stocks)
    assert b["n"] == 3
    assert b["above_ma20"] == 2 and b["above_ma60"] == 1
    assert b["mom_pos"] == 2
    assert b["foreign_buy"] == 1
    assert b["above_ma20_pct"] == round(2 / 3, 2)


def test_aggregate_breadth_empty():
    b = aggregate_breadth({})
    assert b["n"] == 0 and b["above_ma20_pct"] == 0.0
