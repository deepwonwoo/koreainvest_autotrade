from src.portfolio.sizing import apply_sector_cap


def test_trims_over_cap_sector():
    target = {"005930": 4, "000660": 1, "035420": 1}      # semi, semi, internet
    prices = {"005930": 100, "000660": 300, "035420": 100}
    sectors = {"005930": "semi", "000660": "semi", "035420": "internet"}
    # equity 1000: semi=400+300=700(70%)>60% → 작은 종목(000660=300) 제거 → semi=400(40%)
    out = apply_sector_cap(target, prices, 1000, sectors, 0.6)
    assert "000660" not in out and "005930" in out and "035420" in out


def test_noop_when_within_cap():
    target = {"005930": 2, "035420": 2}
    prices = {"005930": 100, "035420": 100}
    sectors = {"005930": "semi", "035420": "internet"}
    assert apply_sector_cap(target, prices, 1000, sectors, 0.6) == target
