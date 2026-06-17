# tests/test_guard_reduce_only.py
from src.engine.baseline import derisk_shares, plan_orders


def test_intraday_ai_can_only_reduce_never_buy():
    """실돈 장중: AI가 노출↑를 원해도 derisk(sell-only)는 보유를 늘리지 않는다(불변식 #6)."""
    holdings = {"005930": 3, "000660": 2}
    prices = {"005930": 70000, "000660": 120000}
    equity = 1_000_000.0
    # 현재 노출 = (210000 + 240000)/1e6 = 0.45. AI가 1.0(증가) 요구.
    tgt = derisk_shares(holdings, prices, equity, target_exposure=1.0, band=0.05)
    assert tgt == holdings                       # 증가 무시(그대로)
    orders = plan_orders(holdings, tgt, prices, equity, 0.05, {})
    assert all(o[0] != "BUY" for o in orders)    # 매수 0


def test_intraday_ai_reduce_is_applied():
    holdings = {"005930": 4}
    prices = {"005930": 70000}
    equity = 1_000_000.0   # 노출 0.28
    tgt = derisk_shares(holdings, prices, equity, target_exposure=0.1, band=0.05)
    assert tgt["005930"] < 4                      # 방어 축소 반영
    orders = plan_orders(holdings, tgt, prices, equity, 0.05, {})
    assert any(o[0] == "SELL" for o in orders)
