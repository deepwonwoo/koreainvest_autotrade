"""
백테스트 변형 실험 — 알고리즘 개선 탐색.
  python scripts/bt_experiments.py [START_YYYYMMDD]
패널을 1회 수집하고 여러 cfg 변형을 같은 데이터로 비교(벤치마크 대비).
"""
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
    """nested override: over(cfg, **{'regime.exposure_floor_by_level': {...}, 'strategy.max_positions': 3})"""
    c = copy.deepcopy(base)
    for dotted, val in paths.items():
        d = c
        keys = dotted.split(".")
        for k in keys[:-1]:
            d = d.setdefault(k, {})
        d[keys[-1]] = val
    return c


CEIL = {0: 0.0, 1: 0.55, 2: 0.85, 3: 1.0}
HIGH = {0: 0.0, 1: 0.70, 2: 1.00, 3: 1.00}
FULL = {0: 0.0, 1: 1.00, 2: 1.00, 3: 1.00}


def variants(cfg):
    base = {"risk.stop_loss": -1.0, "risk.trailing_stop": -0.15}  # 고정손절 제거 + 넓은 트레일링
    return {
        "S0 baseline(orig)":          cfg,
        "S1 HIGH+trail15+rebal20 N5": over(cfg, **{**base, "regime.exposure_floor_by_level": HIGH, "strategy.rebalance_days": 20}),
        "S2 FULL+trail15+rebal20 N5": over(cfg, **{**base, "regime.exposure_floor_by_level": FULL, "strategy.rebalance_days": 20}),
        "S3 HIGH+trail15+rebal20 N4": over(cfg, **{**base, "regime.exposure_floor_by_level": HIGH, "strategy.rebalance_days": 20, "strategy.max_positions": 4}),
        "S4 FULL+trail15+rebal10 N5": over(cfg, **{**base, "regime.exposure_floor_by_level": FULL, "strategy.rebalance_days": 10}),
        "S5 HIGH+trail18+rebal20 N5": over(cfg, **{"risk.stop_loss": -1.0, "risk.trailing_stop": -0.18, "regime.exposure_floor_by_level": HIGH, "strategy.rebalance_days": 20}),
        "S6 FULL+trail15+rebal20 N4": over(cfg, **{**base, "regime.exposure_floor_by_level": FULL, "strategy.rebalance_days": 20, "strategy.max_positions": 4}),
        "S7 HIGH+trail15+rebal15 N5": over(cfg, **{**base, "regime.exposure_floor_by_level": HIGH, "strategy.rebalance_days": 15}),
    }


def main():
    cfg = load_config("config")
    start = sys.argv[1] if len(sys.argv) > 1 else "20200101"
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    proxy = cfg["strategy"].get("etf_code", "069500")
    trade = [u["code"] for u in cfg["universe"] if u["code"] != proxy]
    client = KISClient(cfg["secrets"], enable_orders=False)
    print(f"데이터 수집 {len(trade)}종 + {proxy}, {start}~{end} …", file=sys.stderr)
    panel = build_price_panel(client, trade + [proxy], start, end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in trade if c in panel}

    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))

    rows = []
    for name, c in variants(cfg).items():
        r = run_backtest(panel_trade, index_close, c, use_regime=True)
        m = metrics.compute(r["equity"])
        rows.append((name, m, r))

    print(f"\n{'전략':30s} {'CAGR':>7s} {'MDD':>7s} {'Sharpe':>7s} {'Vol':>6s} {'회전':>6s}")
    print("-" * 70)
    print(f"{'④ KODEX200 보유(벤치)':30s} {bench['cagr']*100:6.1f}% {bench['mdd']*100:6.1f}% "
          f"{bench['sharpe']:7.2f} {bench['ann_vol']*100:5.1f}% {'보유':>6s}")
    print("-" * 70)
    for name, m, r in rows:
        beat = "★" if (m["cagr"] > bench["cagr"] and m["mdd"] >= bench["mdd"]) else \
               ("+" if m["sharpe"] > bench["sharpe"] else " ")
        print(f"{name:30s} {m['cagr']*100:6.1f}% {m['mdd']*100:6.1f}% "
              f"{m['sharpe']:7.2f} {m['ann_vol']*100:5.1f}% {r['turnover_x']:5.0f}x {beat}")
    print("\n★=CAGR·MDD 모두 벤치 우위, +=Sharpe 우위")


if __name__ == "__main__":
    main()
