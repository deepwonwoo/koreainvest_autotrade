from src.engine.baseline import should_rebalance, derisk_shares


def test_first_run_rebalances():
    do, r = should_rebalance({}, "2026-06-11", 20)
    assert do is True


def test_no_rebalance_before_period():
    r = {"last_date": "2026-06-10", "runs_since": 0, "counted_date": "2026-06-10"}
    do, r = should_rebalance(r, "2026-06-11", 20)
    assert do is False and r["runs_since"] == 1


def test_rebalance_on_period():
    r = {"last_date": "2026-05-01", "runs_since": 19, "counted_date": "2026-06-10"}
    do, r = should_rebalance(r, "2026-06-11", 20)
    assert do is True and r["runs_since"] == 20


def test_same_day_not_double_counted():
    r = {"last_date": "2026-06-10", "runs_since": 5, "counted_date": "2026-06-11"}
    do, r = should_rebalance(r, "2026-06-11", 20)
    assert r["runs_since"] == 5 and do is False


def test_derisk_proportional_sell_down():
    holdings = {"A": 10, "B": 10}
    prices = {"A": 100, "B": 100}
    out = derisk_shares(holdings, prices, equity=2000, target_exposure=0.5)
    assert out == {"A": 5, "B": 5}          # 노출 1.0 → 0.5 비례 축소


def test_derisk_small_holdings_rounds_not_floors():
    # 80%→40% 디리스크: 2주×0.5=1주(반올림). int() 내림이면 0주=전량청산이 돼버림
    holdings = {"A": 2, "B": 2, "C": 1}
    prices = {"A": 105_700, "B": 110_800, "C": 302_500}
    out = derisk_shares(holdings, prices, equity=916_000, target_exposure=0.4)
    assert out["A"] == 1 and out["B"] == 1      # 2주 → 1주 (전량 아님)
    assert sum(out.values()) > 0                 # 청산이 아니다


def test_derisk_never_buys_or_churns():
    holdings = {"A": 10}
    prices = {"A": 100}
    # 목표가 현재노출 이상 → 그대로(매수 없음)
    assert derisk_shares(holdings, prices, 2000, 0.9) == {"A": 10}
    # 밴드 내 미세 차이 → 그대로(미세 매도 안 함)
    assert derisk_shares(holdings, prices, 1000, 0.97) == {"A": 10}
