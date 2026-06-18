"""전략 재설계 리서치 — 유니버스 × 자본 × 반응성 스윕.

실주문 0. 같은 백테스트 엔진으로 변형만 비교한다.
  python scripts/bt_redesign.py
질문:
  (1) 저렴한 'active' 유니버스가 big20보다 나은가?
  (2) 자본 100/200/500만에서 각각 어떤가?(소액 affordability 영향)
  (3) 더 빠른(반응적) 파라미터가 느린 전략을 이기나?(실시간성 가설 검증)
주: 2020+ 가 1차 기준, 2018+ 는 강건성 보조.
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
    for dotted, val in paths.items():
        d = c
        ks = dotted.split(".")
        for k in ks[:-1]:
            d = d.setdefault(k, {})
        d[ks[-1]] = val
    return c


def _row(label, pt, index_close, cfg, **ov):
    c = over(cfg, **ov)
    r = run_backtest(pt, index_close, c, use_regime=True)
    m = metrics.compute(r["equity"])
    print(f"{label:24s}{m['cagr']*100:6.1f}%{m['mdd']*100:7.1f}%"
          f"{m['sharpe']:8.2f}{r['turnover_x']:6.0f}x")


def main():
    cfg = load_config("config")
    proxy = cfg["strategy"].get("etf_code", "069500")
    big20 = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    active = [c for c in cfg.get("universes", {}).get("active", []) if c != proxy]
    allcodes = sorted(set(big20) | set(active) | {proxy})
    client = KISClient(cfg["secrets"], enable_orders=False)

    for start_label, start in [("2020+", "20200101"), ("2018+", "20180101")]:
        end = dt.datetime.now(KST).strftime("%Y%m%d")
        print(f"\n[수집] {start}~{end} {len(allcodes)}종 …", file=sys.stderr)
        panel = build_price_panel(client, allcodes, start, end)
        if proxy not in panel:
            print("proxy 데이터 없음 → 스킵", file=sys.stderr)
            continue
        index_close = panel[proxy].set_index("date")["close"].astype(float)
        bench = metrics.compute(buy_and_hold(proxy, panel, cfg))
        unis = {"big20": [c for c in big20 if c in panel],
                "active(저렴)": [c for c in active if c in panel]}

        print(f"\n===== {start_label}  벤치 KODEX200: "
              f"CAGR {bench['cagr']*100:.1f}% / MDD {bench['mdd']*100:.1f}% / Sharpe {bench['sharpe']:.2f} =====")
        print(f"{'유니버스 · 자본':24s}{'CAGR':>7s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>7s}")
        print("-" * 55)
        for uname, codes in unis.items():
            pt = {c: panel[c] for c in codes}
            for cap in (1_000_000, 2_000_000, 5_000_000):
                _row(f"{uname} {cap//10000}만", pt, index_close, cfg,
                     **{"backtest.initial_capital": cap})

        print(f"\n-- 반응성 비교(active 유니버스, 느림 vs 빠름) --")
        pt = {c: panel[c] for c in unis["active(저렴)"]}
        for cap in (2_000_000, 5_000_000):
            for tag, ov in [
                ("느림 rebal20", {}),
                ("중간 rebal10", {"strategy.rebalance_days": 10}),
                ("빠름 rebal5", {"strategy.rebalance_days": 5}),
                ("빠른MA rebal10", {"strategy.rebalance_days": 10, "strategy.ma_fast": 10,
                                    "strategy.ma_slow": 30, "strategy.momentum_lookback": 60}),
            ]:
                _row(f"{cap//10000}만 {tag}", pt, index_close, cfg,
                     **{"backtest.initial_capital": cap, **ov})


if __name__ == "__main__":
    main()
