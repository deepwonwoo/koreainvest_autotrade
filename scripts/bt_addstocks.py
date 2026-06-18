"""추가 6종 영향 — 현재(21종) vs 직전(15종), 500만 2020+. 코드 유효성도 점검. 실주문 0."""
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
ADDED = ["105560", "069960", "015760", "298040", "402340", "051910"]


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
    names = {u["code"]: u["name"] for u in cfg["universe"]}
    cur = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    prior = [c for c in cur if c not in ADDED]
    client = KISClient(cfg["secrets"], enable_orders=False)
    panel = build_price_panel(client, cur + [proxy], "20200101",
                              dt.datetime.now(KST).strftime("%Y%m%d"))

    print("\n[추가 6종 데이터 유효성]")
    for c in ADDED:
        if c in panel and len(panel[c]) > 0:
            d = panel[c]
            print(f"  ✓ {names.get(c, c)}({c}): {len(d)}봉 {d['date'].min()}~{d['date'].max()}")
        else:
            print(f"  ❌ {names.get(c, c)}({c}): 데이터 없음 — 코드 확인 필요")

    index_close = panel[proxy].set_index("date")["close"].astype(float)
    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))
    reb = cfg["strategy"]["rebalance_days"]
    print(f"\n===== 2020+ · 500만 · 추가 영향 (rebal{reb}) =====")
    print(f"벤치 KODEX200: CAGR {bench['cagr']*100:.1f}% / MDD {bench['mdd']*100:.1f}% / Sharpe {bench['sharpe']:.2f}")
    print(f"\n{'유니버스':18s}{'CAGR':>7s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>7s}")
    print("-" * 50)
    eq_cur = None
    for name, codes in [("직전 15종", prior), ("현재 21종(+6)", cur)]:
        pt = {c: panel[c] for c in codes if c in panel}
        c500 = over(cfg, **{"backtest.initial_capital": 5_000_000})
        r = run_backtest(pt, index_close, c500, use_regime=True)
        m = metrics.compute(r["equity"])
        if name.startswith("현재"):
            eq_cur = r["equity"]
        print(f"{name:18s}{m['cagr']*100:6.1f}%{m['mdd']*100:7.1f}%{m['sharpe']:8.2f}{r['turnover_x']:6.0f}x")

    from scripts.bt_universe_week import block_returns, print_dist
    print_dist("1주(5거래일)", block_returns(eq_cur, 5), 5_000_000)
    print_dist("1달(20거래일)", block_returns(eq_cur, 20), 5_000_000)
    print("\n주의: 1주~1달은 노이즈 비중 큼. 평가는 '벤치 대비'로.")


if __name__ == "__main__":
    main()
