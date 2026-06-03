import pandas as pd
from src.strategy.trend_swing import rank_candidates


def test_rank_orders_by_score_and_filters_ineligible():
    elig = pd.Series({"A": True, "B": True, "C": False})
    score = pd.Series({"A": 0.1, "B": 0.5, "C": 0.9})
    assert rank_candidates(elig, score) == ["B", "A"]   # C 부적격, B>A


def test_rank_drops_nan_scores():
    elig = pd.Series({"A": True, "B": True})
    score = pd.Series({"A": float("nan"), "B": 0.2})
    assert rank_candidates(elig, score) == ["B"]
