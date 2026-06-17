# src/strategy/active_swing.py
"""데일리 액티브 스윙(paper 전용) — 빠른 MA·짧은 모멘텀·매일 재배분.

느린 전략(trend_swing)과 같은 신호 엔진을 재사용하되 파라미터만 공격적으로:
적격 = 종가>MA5 & 종가>MA20, 점수 = 20일 모멘텀. 노출은 레짐 하드천장(floor 없음)
+ AI 하향 클램프. 사이징은 baseline_target_shares 재사용(매수가능 필터·자본별 N).
"""
from __future__ import annotations

import copy

import pandas as pd

from src.strategy.base import Strategy, StrategyContext, register
from src.strategy.trend_swing import compute_signals, rank_candidates
from src.regime.regime import confirmed_regime, exposure_ceiling_for_level
from src.portfolio.sizing import baseline_target_shares


def active_cfg(cfg: dict) -> dict:
    """active_swing 파라미터를 strategy/risk 에 주입한 cfg 깊은복사.

    레짐은 건드리지 않는다 — 시장 레짐(200일 Faber 필터)은 시스템 공통 지표라
    전략별로 포크하지 않는다(액티브도 동일 레짐 천장을 따른다)."""
    a = cfg.get("active_swing", {})
    eff = copy.deepcopy(cfg)
    eff.setdefault("strategy", {})
    eff["strategy"]["ma_fast"] = int(a.get("ma_fast", 5))
    eff["strategy"]["ma_slow"] = int(a.get("ma_slow", 20))
    eff["strategy"]["momentum_lookback"] = int(a.get("momentum_lookback", 20))
    eff["strategy"]["max_positions"] = int(a.get("max_positions", 5))
    eff["strategy"]["min_position_value"] = int(a.get("min_position_value", 150000))
    eff.setdefault("risk", {})
    eff["risk"]["trailing_stop"] = float(a.get("trailing_stop", -0.05))
    return eff


def active_exposure(level: int, decision: dict | None, cfg: dict) -> float:
    """레짐 하드천장(floor 미적용) + AI 하향 클램프. RISK-OFF(0) → 0."""
    exp = exposure_ceiling_for_level(level, cfg)
    if decision is not None:
        exp = min(exp, float(decision.get("target_exposure", exp)))
    return max(0.0, exp)


def compute_active_ranked(panel: dict, index_close: pd.Series,
                          decision: dict | None, cfg: dict) -> tuple[list[str], int]:
    """오늘 적격 후보(점수순, veto 제외) + 레짐 레벨. cfg 는 active_cfg 적용본."""
    close_df, elig_df, score_df = compute_signals(panel, cfg)
    last = close_df.index[-1]
    reg = confirmed_regime(index_close.reindex(close_df.index).ffill(), cfg)
    level = int(reg.loc[last])
    ranked = rank_candidates(elig_df.loc[last], score_df.loc[last])
    vetoes = set((decision or {}).get("vetoes", []) or [])
    ranked = [c for c in ranked if c not in vetoes]
    return ranked, level


# src/strategy/active_swing.py  (append at end)
class ActiveSwingStrategy(Strategy):
    name = "active_swing"

    def universe(self, cfg: dict) -> list[str]:
        return list(cfg.get("universes", {}).get("active", []))

    def effective_cfg(self, cfg: dict) -> dict:
        return active_cfg(cfg)

    def propose_targets(self, ctx: StrategyContext) -> dict[str, int]:
        cfg = ctx.cfg  # 이미 effective_cfg 적용본
        ranked, level = compute_active_ranked(ctx.panel, ctx.index_close, ctx.decision, cfg)
        exp = active_exposure(level, ctx.decision, cfg)
        ctx.meta["regime_level"] = level
        ctx.meta["exposure"] = exp
        if exp <= 0 or not ranked:
            return {}
        weights = (ctx.decision or {}).get("tilts") or None
        return baseline_target_shares(ranked, ctx.prices, exp, ctx.equity, cfg, weights)


register(ActiveSwingStrategy())
