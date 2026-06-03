"""
리스크 하드 룰 — 전략/AI가 못 넘는 안전장치.
- 일일 최대손실: 당일 시작 평가액 대비 하락이 한도 초과 → 신규매수 중단.
- 누적 MDD: 사상 최고 평가액 대비 하락이 한도 초과 → 보수화(매수중단/청산).
상태는 state/risk.json 에 영속(거래일·시작평가액·최고평가액).
"""
from __future__ import annotations

import logging

from src.utils import state

logger = logging.getLogger(__name__)


def evaluate(equity: float, cfg: dict) -> dict:
    rcfg = cfg.get("risk", {})
    daily_max = float(rcfg.get("daily_max_loss", -0.03))
    mdd_max = float(rcfg.get("max_drawdown", -0.12))

    r = state.load_json("risk.json", {})
    today = state.today_str()

    # 당일 시작 평가액
    if r.get("date") != today or "day_start_equity" not in r:
        r["date"] = today
        r["day_start_equity"] = equity
    # 사상 최고 평가액
    r["peak_equity"] = max(float(r.get("peak_equity", equity)), equity)

    day_ret = (equity - r["day_start_equity"]) / r["day_start_equity"] if r["day_start_equity"] else 0
    drawdown = (equity - r["peak_equity"]) / r["peak_equity"] if r["peak_equity"] else 0

    block_buys = False
    force_liquidate = False
    reasons = []
    if day_ret <= daily_max:
        block_buys = True
        reasons.append(f"일일손실 {day_ret:.1%} ≤ 한도 {daily_max:.0%} → 신규매수 중단")
    if drawdown <= mdd_max:
        block_buys = True
        force_liquidate = True
        reasons.append(f"누적낙폭(MDD) {drawdown:.1%} ≤ 한도 {mdd_max:.0%} → 보수화·청산")

    r["last_equity"] = equity
    r["last_day_ret"] = day_ret
    r["last_drawdown"] = drawdown
    state.save_json("risk.json", r)

    return {
        "block_buys": block_buys,
        "force_liquidate": force_liquidate,
        "day_ret": day_ret,
        "drawdown": drawdown,
        "reasons": reasons,
    }


def check_exits(holdings: dict, prices: dict, cfg: dict, peaks: dict) -> dict:
    """보유종목 손절·트레일링 점검. peaks(종목별 고점가 dict)를 in-place 갱신.
    반환 {code: reason} = 전량매도 대상."""
    rcfg = cfg.get("risk", {})
    stop = float(rcfg.get("stop_loss", -0.07))
    trail = float(rcfg.get("trailing_stop", -0.10))
    to_sell: dict[str, str] = {}
    for code, h in holdings.items():
        p = prices.get(code)
        avg = float(h.get("avg_price", 0))
        if not p or avg <= 0:
            continue
        peak = max(float(peaks.get(code, avg)), float(p))
        peaks[code] = peak
        from_entry = p / avg - 1
        from_peak = p / peak - 1
        if from_entry <= stop:
            to_sell[code] = f"고정손절 {from_entry:.1%}"
        elif from_peak <= trail:
            to_sell[code] = f"트레일링 {from_peak:.1%}"
    return to_sell
