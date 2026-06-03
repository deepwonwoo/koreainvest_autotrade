"""
레짐(시장 국면) 산출 — 룰 기반 기본값.

지수(또는 KODEX200 프록시) 일봉으로 위험도 0~3을 매긴다.
핵심은 Faber식 장기추세 필터: **지수가 200일선 아래면 RISK-OFF(0)** → 하락장 회피.
히스테리시스로 경계에서의 잦은 전환(휩쏘)을 억제해 저회전을 유지한다.

백테스트와 실매매가 동일 함수를 쓴다(plan 원칙).
"""
from __future__ import annotations

import pandas as pd

from src.data.indicators import sma, slope


def raw_regime(index_close: pd.Series, cfg: dict) -> pd.Series:
    """히스테리시스 적용 전 원시 레벨(0~3)."""
    rcfg = cfg.get("regime", {})
    ma_long = sma(index_close, rcfg.get("index_ma_long", 200))
    ma_mid = sma(index_close, rcfg.get("index_ma_mid", 60))
    mid_rising = slope(ma_mid, 20) > 0

    above_long = index_close > ma_long
    above_mid = index_close > ma_mid

    level = pd.Series(0, index=index_close.index, dtype="float")
    # 200일선 위에서만 위험자산 보유 허용
    level = level.where(~above_long, 1)
    level = level.where(~(above_long & above_mid), 2)
    level = level.where(~(above_long & above_mid & mid_rising), 3)
    # 워밍업(지표 NaN) 구간은 RISK-OFF(0)로 보수 처리
    level = level.where(ma_long.notna(), 0)
    return level.astype(int)


def confirmed_regime(index_close: pd.Series, cfg: dict) -> pd.Series:
    """N일 연속 동일할 때만 레벨 전환(휩쏘 억제)."""
    confirm_days = int(cfg.get("regime", {}).get("confirm_days", 3))
    raw = raw_regime(index_close, cfg)
    out = []
    current = 0
    streak_val = None
    streak_len = 0
    for v in raw:
        if v == streak_val:
            streak_len += 1
        else:
            streak_val, streak_len = v, 1
        # 즉시 보수화(레벨 하락)는 빠르게, 공격화(상승)는 confirm_days 후
        if v < current:
            current = v
        elif streak_len >= confirm_days:
            current = v
        out.append(current)
    return pd.Series(out, index=index_close.index, dtype=int)


def exposure_floor_for_level(level: int, cfg: dict) -> float:
    """레짐별 baseline 노출(보수 기준). 룰 엔진의 기본 노출."""
    table = cfg.get("regime", {}).get(
        "exposure_floor_by_level", {0: 0.0, 1: 0.35, 2: 0.55, 3: 0.85})
    table = {int(k): float(v) for k, v in table.items()}
    return table.get(int(level), 0.0)


def exposure_ceiling_for_level(level: int, cfg: dict) -> float:
    """레짐별 하드 노출 천장(AI도 못 넘음)."""
    table = cfg.get("regime", {}).get(
        "exposure_ceiling_by_level", {0: 0.0, 1: 0.55, 2: 0.85, 3: 1.0})
    table = {int(k): float(v) for k, v in table.items()}
    return table.get(int(level), 0.0)
