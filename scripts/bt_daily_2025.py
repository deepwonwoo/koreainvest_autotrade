"""매일(rebal1) 등 주기별 — 200만, 2025+ vs 2020+(대조), 현재 21종. 실주문 0.

사용자: "200만 매일 리밸런싱하면 2025+ 데이터로 어떤가? 더 active+수익."
→ 2025+(요청)만 보면 특정 국면에 과적합될 수 있어 2020+ 전체를 나란히 둔다.
  python scripts/bt_daily_2025.py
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
W25 = "20250101"


def over(base, **paths):
    c = copy.deepcopy(base)
    for dotted, v in paths.items():
        node = c
        ks = dotted.split(".")
        for k in ks[:-1]:
            node = node.setdefault(k, {})
        node[ks[-1]] = v
    return c


def line(label, eq, turn=None):
    m25 = metrics.compute(eq[eq.index >= W25])
    m20 = metrics.compute(eq)
    t = f"{turn:>5.0f}x" if turn is not None else "   보유"
    print(f"{label:14s}│{m25['cagr']*100:7.1f}%{m25['mdd']*100:7.1f}%{m25['sharpe']:7.2f}"
          f"  │{m20['cagr']*100:7.1f}%{m20['mdd']*100:7.1f}%{m20['sharpe']:7.2f}{t:>7s}")


def main():
    cfg = load_config("config")
    proxy = cfg["strategy"].get("etf_code", "069500")
    trade = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    client = KISClient(cfg["secrets"], enable_orders=False)
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    panel = build_price_panel(client, trade + [proxy], "20200101", end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    pt = {c: panel[c] for c in trade if c in panel}

    print("\n            │     2025+ (요청·짧음)      │      2020+ (전체·신뢰)")
    print(f"{'주기 · 200만':14s}│{'CAGR':>8s}{'MDD':>7s}{'Sharpe':>7s}  │{'CAGR':>8s}{'MDD':>7s}{'Sharpe':>7s}{'회전':>7s}")
    print("─" * 74)
    bh = buy_and_hold(proxy, panel, cfg)
    line("벤치 KODEX200", bh)
    print("─" * 74)
    for reb in (1, 5, 7, 15, 20):
        c = over(cfg, **{"backtest.initial_capital": 2_000_000, "strategy.rebalance_days": reb})
        r = run_backtest(pt, index_close, c, use_regime=True)
        line(f"매일 rebal{reb}" if reb == 1 else f"rebal{reb}", r["equity"], r["turnover_x"])
    print("\n해석: 2025+는 ~1.5년 강세장 한 토막이라 노이즈 큼. 2020+(폭락·약세장 포함)가 진짜 신뢰.")


if __name__ == "__main__":
    main()
