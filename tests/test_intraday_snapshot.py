# tests/test_intraday_snapshot.py
from src.engine.collect import build_intraday_snapshot


def test_intraday_snapshot_is_light_and_has_holdings_pnl():
    positions = {"holdings": {
        "005930": {"name": "삼성전자", "pnl_rate": -0.03, "value": 300000},
        "000660": {"name": "SK하이닉스", "pnl_rate": 0.05, "value": 250000}}}
    snap = build_intraday_snapshot(regime_level=1,
                                   kospi={"last": 2700.0, "change_pct": -1.5},
                                   us={"nasdaq_fut": {"change_pct": -0.8}},
                                   positions=positions,
                                   etf_proxy={"code": "069500", "close": 30000.0})
    assert snap["intraday"] is True
    assert snap["regime_level"] == 1
    assert snap["kospi"]["change_pct"] == -1.5
    assert snap["holdings_pnl"]["005930"]["pnl_rate"] == -0.03
    assert "stocks" not in snap          # 무거운 종목 루프 생략(경량)
    assert "방어" in snap["note"]


def test_intraday_snapshot_handles_no_positions():
    snap = build_intraday_snapshot(1, None, {}, {}, {"code": "069500", "close": 1.0})
    assert snap["holdings_pnl"] == {}
