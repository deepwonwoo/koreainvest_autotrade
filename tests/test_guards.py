import datetime as dt
from src.engine import guards


def _cfg():
    return {"guardrails": {"market_open": "09:00", "market_close": "15:20",
                           "price_max_change_pct": 31.0, "daily_max_orders": 12,
                           "max_order_notional_pct": 0.5}}


def test_is_tradeable_time():
    cfg = _cfg()
    wed_10 = dt.datetime(2026, 6, 3, 10, 0)      # 수 10:00
    sat_10 = dt.datetime(2026, 6, 6, 10, 0)      # 토
    wed_16 = dt.datetime(2026, 6, 3, 16, 0)      # 장 마감 후
    assert guards.is_tradeable_time(wed_10, cfg) is True
    assert guards.is_tradeable_time(sat_10, cfg) is False
    assert guards.is_tradeable_time(wed_16, cfg) is False


def test_price_sane():
    cfg = _cfg()
    assert guards.price_sane(50000, 3.2, cfg) is True
    assert guards.price_sane(0, 0, cfg) is False           # 0원 글리치
    assert guards.price_sane(50000, 45.0, cfg) is False    # 전일대비 45% = 비정상


def test_order_within_caps():
    cfg = _cfg()
    assert guards.order_within_caps(400_000, 1_000_000, day_count=0, cfg=cfg) is True
    assert guards.order_within_caps(600_000, 1_000_000, day_count=0, cfg=cfg) is False
    assert guards.order_within_caps(100_000, 1_000_000, day_count=12, cfg=cfg) is False


def test_halt_active(tmp_path):
    assert guards.halt_active(str(tmp_path)) is False
    (tmp_path / "HALT").write_text("stop")
    assert guards.halt_active(str(tmp_path)) is True
