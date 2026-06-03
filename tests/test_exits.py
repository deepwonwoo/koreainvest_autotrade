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
