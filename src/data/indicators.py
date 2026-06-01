"""기술 지표 — 백테스트·실매매 공통 사용."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def momentum(s: pd.Series, n: int) -> pd.Series:
    """n일 수익률(과거 대비 현재)."""
    return s / s.shift(n) - 1.0


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average True Range (절대값)."""
    h, l, c = df["high"], df["low"], df["close"]
    prev_c = c.shift(1)
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=n).mean()


def slope(s: pd.Series, n: int) -> pd.Series:
    """n일 전 대비 상승 여부용 단순 기울기(차분)."""
    return s - s.shift(n)


def drawdown(equity: pd.Series) -> pd.Series:
    peak = equity.cummax()
    return equity / peak - 1.0
