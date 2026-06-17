# scripts/bt_active.py
"""액티브 룰셋 사전 백테스트(검증, 스펙 §5-1).

느린 전략과 '동일한' 백테스트 엔진을 액티브 파라미터(MA5/MA20/모멘텀20/매일리밸/
트레일−5%)로 액티브 유니버스 위에서 돌려 — 느린 전략·벤치마크와 비교한다.
액티브가 Sharpe·MDD에서 열위면: paper로만 운용(실돈 전환 보류)의 데이터 근거.
  python scripts/bt_active.py [START_YYYYMMDD]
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
HIGH = {0: 0.0, 1: 0.70, 2: 1.00, 3: 1.00}


def active_backtest_cfg(cfg: dict) -> dict:
    """액티브 룰셋 cfg(깊은복사): 빠른 MA·짧은 모멘텀·매일 리밸·타이트 트레일·고노출."""
    a = cfg.get("active_swing", {})
    c = copy.deepcopy(cfg)
    c["strategy"]["ma_fast"] = 5
    c["strategy"]["ma_slow"] = 20
    c["strategy"]["momentum_lookback"] = 20
    c["strategy"]["rebalance_days"] = 1
    c["strategy"]["min_position_value"] = int(a.get("min_position_value", 150000))
    c["risk"]["trailing_stop"] = float(a.get("trailing_stop", -0.05))
    c["risk"]["stop_loss"] = -0.20
    c["regime"]["exposure_floor_by_level"] = HIGH
    return c


def main():
    cfg = load_config("config")
    start = sys.argv[1] if len(sys.argv) > 1 else "20200101"
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    proxy = cfg["strategy"].get("etf_code", "069500")
    active = list(cfg.get("universes", {}).get("active", []))
    trade = [c for c in active if c != proxy]
    client = KISClient(cfg["secrets"], enable_orders=False)
    print(f"수집 {len(trade)}종 + {proxy}, {start}~{end}", file=sys.stderr)
    panel = build_price_panel(client, trade + [proxy], start, end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in trade if c in panel}

    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))
    slow = run_backtest(panel_trade, index_close, cfg, use_regime=True)
    fast = run_backtest(panel_trade, index_close, active_backtest_cfg(cfg), use_regime=True)
    ms, mf = metrics.compute(slow["equity"]), metrics.compute(fast["equity"])

    print(f"\n{'전략':22s}{'CAGR':>8s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>8s}")
    print("-" * 54)
    print(f"{'벤치 KODEX200':22s}{bench['cagr']*100:7.1f}%{bench['mdd']*100:7.1f}%"
          f"{bench['sharpe']:8.2f}{'보유':>8s}")
    print(f"{'느린(액티브유니버스)':22s}{ms['cagr']*100:7.1f}%{ms['mdd']*100:7.1f}%"
          f"{ms['sharpe']:8.2f}{slow['turnover_x']:7.0f}x")
    print(f"{'액티브 룰셋':22s}{mf['cagr']*100:7.1f}%{mf['mdd']*100:7.1f}%"
          f"{mf['sharpe']:8.2f}{fast['turnover_x']:7.0f}x")
    print("\n해석: 액티브가 Sharpe·MDD 열위면 = paper로만(실돈 전환 보류)의 데이터 근거.")


if __name__ == "__main__":
    main()
