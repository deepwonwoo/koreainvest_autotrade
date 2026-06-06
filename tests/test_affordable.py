from src.portfolio.sizing import affordable_map


def test_affordable_map(cfg):
    # equity 1,000,000 → N=4, budget=min(250000, 350000)=250000
    prices = {"A": 360_500, "B": 16_690}     # A>250k 불가, B 가능
    m = affordable_map(prices, 1_000_000, cfg)
    assert m["A"] is False and m["B"] is True


def test_affordable_map_zero_equity(cfg):
    assert affordable_map({"A": 100}, 0, cfg) == {"A": False}
