from src.portfolio.sizing import target_position_count, size_positions


def test_count_scales_with_capital():
    assert target_position_count(1_000_000, 250_000, 5) == 4
    assert target_position_count(5_000_000, 250_000, 5) == 5   # 천장
    assert target_position_count(200_000, 250_000, 5) == 1     # 최소 1
    assert target_position_count(0, 250_000, 5) == 0


def test_unaffordable_top_name_skipped():
    ranked = ["005930", "034220"]                       # 비싼주, 싼주
    prices = {"005930": 360_500, "034220": 16_690}
    got = size_positions(ranked, prices, investable=500_000, n=2,
                         per_name_cap=0.35, equity=1_000_000)
    assert "005930" not in got                          # 250k 예산으론 1주도 못 삼
    assert got["034220"] == 14                          # 250000 // 16690


def test_weighted_allocation_tilts_budget():
    ranked = ["A", "B"]
    prices = {"A": 100, "B": 100}
    # investable 1,000,000, n=2, weights A:2 B:1 → A 2/3, B 1/3 (per_name_cap 큼)
    got = size_positions(ranked, prices, 1_000_000, n=2, per_name_cap=0.9,
                         equity=1_000_000, weights={"A": 2.0, "B": 1.0})
    assert got["A"] > got["B"]
    assert got["A"] == int(1_000_000 * (2 / 3) // 100)
