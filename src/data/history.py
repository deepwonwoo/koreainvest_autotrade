"""
일봉 히스토리 수집·캐시.

KIS 기간별시세는 호출당 ~100봉만 반환하므로, 종료일을 과거로 옮기며
반복 호출해 수년치를 모은다. 결과는 data/history/{code}.csv 로 캐시하여
재실행 시 네트워크 호출을 최소화한다.
"""
from __future__ import annotations

import time
import datetime as dt
import logging
from pathlib import Path

import pandas as pd

from src.kis import endpoints as ep

logger = logging.getLogger(__name__)

HIST_DIR = Path("data/history")
COLS = ["date", "open", "high", "low", "close", "volume"]


def _csv_path(code: str) -> Path:
    return HIST_DIR / f"{code}.csv"


def load_cached(code: str) -> pd.DataFrame | None:
    p = _csv_path(code)
    if not p.exists():
        return None
    df = pd.read_csv(p, dtype={"date": str})
    return df


def _save(code: str, df: pd.DataFrame) -> None:
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    df.sort_values("date").drop_duplicates("date").to_csv(_csv_path(code), index=False)


def fetch_range(client, code: str, start: str, end: str,
                market: str = ep.MRKT_STOCK, max_windows: int = 60) -> pd.DataFrame:
    """[start, end] 구간 일봉을 윈도우 페이지네이션으로 수집(YYYYMMDD)."""
    all_rows: list[dict] = []
    cur_end = end
    for _ in range(max_windows):
        window = client.get_daily_chart(code, start, cur_end, market=market)
        if not window:
            break
        all_rows = window + all_rows
        oldest = window[0]["date"]
        if oldest <= start:
            break
        # 다음 윈도우: 가장 오래된 날짜 하루 전으로 종료일 이동
        prev = dt.datetime.strptime(oldest, "%Y%m%d") - dt.timedelta(days=1)
        new_end = prev.strftime("%Y%m%d")
        if new_end >= cur_end:  # 진전 없음 방지
            break
        cur_end = new_end
        time.sleep(0.05)
    if not all_rows:
        return pd.DataFrame(columns=COLS)
    df = pd.DataFrame(all_rows)[COLS].drop_duplicates("date").sort_values("date")
    df = df[(df["date"] >= start) & (df["date"] <= end)].reset_index(drop=True)
    return df


def get_history(client, code: str, start: str, end: str,
                market: str = ep.MRKT_STOCK, use_cache: bool = True) -> pd.DataFrame:
    """캐시 우선 + 부족분만 추가 수집해 [start,end] 일봉 반환."""
    cached = load_cached(code) if use_cache else None
    if cached is not None and not cached.empty:
        have_min, have_max = cached["date"].min(), cached["date"].max()
        parts = [cached]
        if start < have_min:  # 과거 보강
            parts.append(fetch_range(client, code, start, have_min, market))
        if end > have_max:    # 최근 보강
            parts.append(fetch_range(client, code, have_max, end, market))
        df = pd.concat(parts).drop_duplicates("date").sort_values("date")
        df = df.reset_index(drop=True)
        _save(code, df)
    else:
        df = fetch_range(client, code, start, end, market)
        if not df.empty:
            _save(code, df)
    out = df[(df["date"] >= start) & (df["date"] <= end)].reset_index(drop=True)
    logger.info("[%s] %d봉 (%s~%s)", code, len(out),
                out["date"].min() if len(out) else "-",
                out["date"].max() if len(out) else "-")
    return out


def build_price_panel(client, codes: list[str], start: str, end: str,
                      use_cache: bool = True) -> dict[str, pd.DataFrame]:
    """여러 종목 일봉을 {code: DataFrame} 으로."""
    panel = {}
    for code in codes:
        df = get_history(client, code, start, end, use_cache=use_cache)
        if not df.empty:
            panel[code] = df
        else:
            logger.warning("[%s] 데이터 없음 → 제외", code)
    return panel
