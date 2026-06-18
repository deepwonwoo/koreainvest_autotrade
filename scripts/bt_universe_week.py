"""유니버스 축소(20→15) 영향 + 500만 주간 수익 분포 (2020+). 실주문 0.

- 축소15(현재 config) vs 전체20(이전) 백테스트 비교.
- 현재 config의 주간(5거래일) 수익 분포 → 500만 1주 시나리오 근거.
  python scripts/bt_universe_week.py
"""
from __future__ import annotations

import sys
import copy
import datetime as dt
import logging
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.kis.client import KISClient, load_config  # noqa: E402
from src.data.history import build_price_panel  # noqa: E402
from src.backtest.engine import run_backtest, buy_and_hold  # noqa: E402
from src.backtest import metrics  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(message)s")
KST = dt.timezone(dt.timedelta(hours=9))
REMOVED = ["034220", "051910", "373220", "000270", "005490"]  # 사용자가 뺀 5종


def over(base, **paths):
    c = copy.deepcopy(base)
    for dotted, v in paths.items():
        node = c
        ks = dotted.split(".")
        for k in ks[:-1]:
            node = node.setdefault(k, {})
        node[ks[-1]] = v
    return c


def block_returns(equity, n) -> np.ndarray:
    vals = list(equity.values)
    return np.array([vals[i] / vals[i - n] - 1 for i in range(n, len(vals), n)
                     if vals[i - n] > 0])


def print_dist(period: str, rets, cap: float):
    p = lambda q: np.percentile(rets, q)
    print(f"\n===== 500만 · {period} 수익 분포 (축소15, 2020+, n={len(rets)}) =====")
    print(f"{'시나리오':16s}{'수익률':>10s}{'500만 손익':>14s}")
    print("-" * 42)
    for label, ret in [("최악(하위5%)", p(5)), ("나쁨(하위25%)", p(25)),
                       ("보통(중앙값)", p(50)), ("좋음(상위25%)", p(75)),
                       ("최고(상위5%)", p(95))]:
        print(f"{label:16s}{ret*100:>9.2f}%{cap*ret:>13,.0f}원")
    print("-" * 42)
    print(f"{'평균(기대)':16s}{rets.mean()*100:>9.2f}%{cap*rets.mean():>13,.0f}원")
    print(f"{'표준편차':16s}{rets.std()*100:>9.2f}%{cap*rets.std():>13,.0f}원")
    print(f"{'역대 최악':16s}{rets.min()*100:>9.2f}%{cap*rets.min():>13,.0f}원")
    print(f"{'역대 최고':16s}{rets.max()*100:>9.2f}%{cap*rets.max():>13,.0f}원")
    print(f"양(+) 비율: {(rets > 0).mean()*100:.0f}%")


def main():
    cfg = load_config("config")
    proxy = cfg["strategy"].get("etf_code", "069500")
    reduced = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    full = sorted(set(reduced) | set(REMOVED))
    allc = sorted(set(full) | {proxy})
    start, end = "20200101", dt.datetime.now(KST).strftime("%Y%m%d")
    client = KISClient(cfg["secrets"], enable_orders=False)
    print(f"[수집] {start}~{end} {len(allc)}종 …", file=sys.stderr)
    panel = build_price_panel(client, allc, start, end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))

    print("\n===== 2020+ · 500만 · 유니버스 비교 =====")
    print(f"벤치 KODEX200: CAGR {bench['cagr']*100:.1f}% / MDD {bench['mdd']*100:.1f}% / Sharpe {bench['sharpe']:.2f}")
    print(f"\n{'유니버스':18s}{'CAGR':>7s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>7s}")
    print("-" * 50)
    eq_reduced = None
    for name, codes in [("축소15(현재)", reduced), ("전체20(이전)", full)]:
        pt = {c: panel[c] for c in codes if c in panel}
        c500 = over(cfg, **{"backtest.initial_capital": 5_000_000})
        r = run_backtest(pt, index_close, c500, use_regime=True)
        m = metrics.compute(r["equity"])
        if name.startswith("축소"):
            eq_reduced = r["equity"]
        print(f"{name:18s}{m['cagr']*100:6.1f}%{m['mdd']*100:7.1f}%{m['sharpe']:8.2f}{r['turnover_x']:6.0f}x")

    # 수익 분포 (현재=축소15, 500만 기준 원화) — 1주 + 1달
    cap = 5_000_000
    print_dist("1주(5거래일)", block_returns(eq_reduced, 5), cap)
    print_dist("1달(20거래일)", block_returns(eq_reduced, 20), cap)
    print("\n주의: 1주~1달은 노이즈 비중 큼. 평가는 '벤치 대비'(절대수익 아님)로.")


if __name__ == "__main__":
    main()
