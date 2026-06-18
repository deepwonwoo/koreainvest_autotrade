# scripts/screen_active_universe.py
"""액티브 유니버스 스크리너(운영 도구).

후보 코드(기본=config universe + universes.active)를 KIS 일봉으로 가져와
유동성(평균 거래대금)·변동성·매수가능성으로 랭킹 → universes.active YAML 출력.
출력 결과를 검토 후 config.yaml 에 손으로 핀(스펙: 코드 하드코딩 금지).

사용: python scripts/screen_active_universe.py [--capital 1000000] [--max 40]
"""
from __future__ import annotations

import sys
import argparse
import datetime as dt
from pathlib import Path

import pandas as pd

# 어느 디렉터리에서 실행해도 src 패키지를 찾도록 저장소 루트를 경로에 추가
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LOOKBACK_DAYS = 60


def score_candidates(panel: dict[str, pd.DataFrame], capital: float,
                     max_names: int) -> list[dict]:
    """{code: 일봉}에서 affordability 통과분을 유동성순으로 랭킹."""
    rows = []
    for code, df in panel.items():
        if df is None or len(df) < 20:
            continue
        d = df.sort_values("date").tail(LOOKBACK_DAYS)
        close = d["close"].astype(float)
        vol = d["volume"].astype(float)
        turnover = float((close * vol).mean())          # 평균 거래대금
        daily_ret = close.pct_change().dropna()
        volat = float(daily_ret.std()) if len(daily_ret) else 0.0
        last_price = float(close.iloc[-1])
        if last_price <= 0:
            continue
        # affordability: 자본의 25%로 최소 1주 살 수 있어야(소수정예 분산 가능)
        if last_price > capital * 0.25:
            continue
        rows.append({"code": code, "turnover": turnover, "volatility": volat,
                     "price": last_price})
    rows.sort(key=lambda r: r["turnover"], reverse=True)
    return rows[:max_names]


def _fetch_panel(codes: list[str]) -> dict[str, pd.DataFrame]:
    from src.kis.client import KISClient, load_config
    from src.data.history import build_price_panel
    cfg = load_config("config")
    client = KISClient(cfg["secrets"], enable_orders=False)
    end = dt.datetime.now().strftime("%Y%m%d")
    start = (dt.datetime.now() - dt.timedelta(days=180)).strftime("%Y%m%d")
    return build_price_panel(client, codes, start, end)


def main():
    from src.kis.client import load_config
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=1_000_000)
    ap.add_argument("--max", type=int, default=40)
    args = ap.parse_args()
    cfg = load_config("config")
    proxy = cfg.get("strategy", {}).get("etf_code", "069500")  # 벤치마크 ETF는 후보에서 제외
    codes = sorted(({u["code"] for u in cfg.get("universe", [])}
                    | set(cfg.get("universes", {}).get("active", []))) - {proxy})
    panel = _fetch_panel(codes)
    ranked = score_candidates(panel, args.capital, args.max)
    print("# scripts/screen_active_universe.py 결과 — 검토 후 config.yaml universes.active 에 핀")
    print("universes:")
    print("  active:")
    for r in ranked:
        print(f'    - "{r["code"]}"   # 가격 {r["price"]:,.0f} 변동성 {r["volatility"]*100:.1f}% '
              f'거래대금 {r["turnover"]:,.0f}')


if __name__ == "__main__":
    main()
