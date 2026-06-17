# tests/test_screen_active.py
import pandas as pd
from scripts import screen_active_universe as scr


def _df(closes, vols):
    n = len(closes)
    dates = [f"202604{i+1:02d}" for i in range(n)]
    return pd.DataFrame({"date": dates, "open": closes, "high": closes,
                         "low": closes, "close": closes, "volume": vols})


def test_score_candidates_ranks_by_turnover_and_filters_price():
    panel = {
        "AAA": _df([1000] * 60, [100000] * 60),    # 저가·고유동성 → 통과, 매수가능
        "BBB": _df([500000] * 60, [10] * 60),       # 초고가 → 100만으로 1주도 부담 → 탈락(affordability)
        "CCC": _df([2000] * 60, [50000] * 60),
    }
    ranked = scr.score_candidates(panel, capital=1_000_000, max_names=10)
    codes = [r["code"] for r in ranked]
    assert "AAA" in codes and "CCC" in codes
    assert "BBB" not in codes
    # 유동성 높은 AAA 가 CCC 보다 앞
    assert codes.index("AAA") < codes.index("CCC")
