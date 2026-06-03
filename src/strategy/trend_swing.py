"""
통합 추세추종 스윙 전략 — 신호 생성.

각 종목에 대해 매일:
  적격 = (종가 > MA20) AND (종가 > MA60) AND (60일 모멘텀 > 0)
  점수 = 60일 모멘텀
백테스트 루프/실매매가 rank_candidates 로 적격 후보를 점수순 정렬하고,
portfolio.sizing 이 자본에 맞춰 정수주로 배분한다(소수정예).
"""
from __future__ import annotations

import pandas as pd

from src.data.indicators import sma, momentum


def compute_signals(panel: dict[str, pd.DataFrame], cfg: dict
                    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """패널 → (close, eligible, score) 정렬 DataFrame (index=date, columns=code)."""
    scfg = cfg.get("strategy", {})
    ma_fast = scfg.get("ma_fast", 20)
    ma_slow = scfg.get("ma_slow", 60)
    mom_n = scfg.get("momentum_lookback", 60)

    closes, eligs, scores = {}, {}, {}
    for code, df in panel.items():
        s = df.set_index("date")["close"].astype(float)
        f = sma(s, ma_fast)
        sl = sma(s, ma_slow)
        mom = momentum(s, mom_n)
        elig = (s > f) & (s > sl) & (mom > 0)
        closes[code] = s
        eligs[code] = elig
        scores[code] = mom

    close_df = pd.DataFrame(closes).sort_index()
    elig_df = pd.DataFrame(eligs).reindex(close_df.index).fillna(False)
    score_df = pd.DataFrame(scores).reindex(close_df.index)
    return close_df, elig_df, score_df


def rank_candidates(elig_row: pd.Series, score_row: pd.Series) -> list[str]:
    """적격(elig True) & score 유효 종목을 점수 내림차순 코드 리스트로 반환."""
    cands = [c for c in elig_row.index
             if bool(elig_row[c]) and pd.notna(score_row[c])]
    cands.sort(key=lambda c: score_row[c], reverse=True)
    return cands
