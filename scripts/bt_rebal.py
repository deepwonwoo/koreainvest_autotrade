"""리밸런스 주기 검증 — big20, 2020+, 5/10/20일 × 200/500만 자본. 벤치(KODEX200) 대비.

사용자 요청: "5일(주1회) 리밸런싱으로 더 짧게 가져가며 수익성도 높일 수 있나?
단, KODEX/코스피 ETF보다 낮으면 그냥 현행 유지." → 데이터로 답한다.
실주문 0. python scripts/bt_rebal.py
"""
from __future__ import annotations

import sys
import copy
import datetime as dt
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.kis.client import KISClient, load_config  # noqa: E402
from src.data.history import build_price_panel  # noqa: E402
from src.backtest.engine import run_backtest, buy_and_hold  # noqa: E402
from src.backtest import metrics  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(message)s")
KST = dt.timezone(dt.timedelta(hours=9))


def over(base, **paths):
    c = copy.deepcopy(base)
    for dotted, v in paths.items():
        node = c
        ks = dotted.split(".")
        for k in ks[:-1]:
            node = node.setdefault(k, {})
        node[ks[-1]] = v
    return c


def main():
    cfg = load_config("config")
    proxy = cfg["strategy"].get("etf_code", "069500")
    big20 = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    start, end = "20200101", dt.datetime.now(KST).strftime("%Y%m%d")
    client = KISClient(cfg["secrets"], enable_orders=False)
    print(f"[수집] {start}~{end} {len(big20)+1}종 …", file=sys.stderr)
    panel = build_price_panel(client, big20 + [proxy], start, end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    pt = {c: panel[c] for c in big20 if c in panel}
    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))

    print("\n===== 2020+ big20 · 리밸런스 주기 비교 =====")
    print(f"벤치 KODEX200: CAGR {bench['cagr']*100:.1f}% / MDD {bench['mdd']*100:.1f}% "
          f"/ Sharpe {bench['sharpe']:.2f}")
    print(f"\n{'자본 · 주기':18s}{'CAGR':>7s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>7s}{'벤치':>8s}")
    print("-" * 60)
    for cap in (2_000_000, 5_000_000):
        for reb in (20, 15, 10, 7, 5):
            c = over(cfg, **{"backtest.initial_capital": cap, "strategy.rebalance_days": reb})
            r = run_backtest(pt, index_close, c, use_regime=True)
            m = metrics.compute(r["equity"])
            win = ("★이김" if (m["sharpe"] > bench["sharpe"] and m["mdd"] >= bench["mdd"])
                   else ("+샤프" if m["sharpe"] > bench["sharpe"] else "-열위"))
            print(f"{f'{cap//10000}만 rebal{reb}':18s}{m['cagr']*100:6.1f}%{m['mdd']*100:7.1f}%"
                  f"{m['sharpe']:8.2f}{r['turnover_x']:6.0f}x{win:>8s}")
    print("\n해석: 5일이 벤치(KODEX200)를 못 이기거나 20일보다 나쁘면 → 현행 20일 유지.")


if __name__ == "__main__":
    main()
