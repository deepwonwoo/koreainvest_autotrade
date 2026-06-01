"""백테스트 성과지표."""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def _to_dt_index(equity: pd.Series) -> pd.Series:
    idx = pd.to_datetime(equity.index, format="%Y%m%d", errors="coerce")
    e = equity.copy()
    e.index = idx
    return e


def compute(equity: pd.Series) -> dict:
    """일별 자산곡선 → 핵심 지표 dict."""
    e = _to_dt_index(equity).dropna()
    if len(e) < 2:
        return {}
    rets = e.pct_change().dropna()
    years = (e.index[-1] - e.index[0]).days / 365.25
    total_return = e.iloc[-1] / e.iloc[0] - 1.0
    cagr = (e.iloc[-1] / e.iloc[0]) ** (1 / years) - 1.0 if years > 0 else np.nan
    ann_vol = rets.std() * np.sqrt(TRADING_DAYS)
    sharpe = (rets.mean() * TRADING_DAYS) / ann_vol if ann_vol > 0 else np.nan
    dd = e / e.cummax() - 1.0
    mdd = dd.min()
    # 하방변동성(Sortino)
    downside = rets[rets < 0].std() * np.sqrt(TRADING_DAYS)
    sortino = (rets.mean() * TRADING_DAYS) / downside if downside > 0 else np.nan
    return {
        "start": e.index[0].strftime("%Y-%m-%d"),
        "end": e.index[-1].strftime("%Y-%m-%d"),
        "years": round(years, 2),
        "total_return": total_return,
        "cagr": cagr,
        "mdd": mdd,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "final_equity": float(e.iloc[-1]),
    }


def format_report(name: str, m: dict, extra: dict | None = None) -> str:
    if not m:
        return f"### {name}\n(데이터 부족)\n"
    lines = [
        f"### {name}",
        f"- 기간: {m['start']} ~ {m['end']} ({m['years']}년)",
        f"- **누적수익률: {m['total_return']*100:+.1f}%** | CAGR: {m['cagr']*100:+.1f}%",
        f"- **최대낙폭(MDD): {m['mdd']*100:.1f}%**",
        f"- 연변동성: {m['ann_vol']*100:.1f}% | Sharpe: {m['sharpe']:.2f} | Sortino: {m['sortino']:.2f}",
        f"- 최종자산: {m['final_equity']:,.0f}원",
    ]
    if extra:
        for k, v in extra.items():
            lines.append(f"- {k}: {v}")
    return "\n".join(lines) + "\n"
