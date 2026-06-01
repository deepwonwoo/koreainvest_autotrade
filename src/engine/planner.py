"""
오늘의 목표 배분 산출 — 백테스트와 동일한 regime/strategy 함수를 재사용.

반환: {
  "targets": {code: weight},   # 목표 비중(합 ≤ 노출상한)
  "regime_level": int,
  "exposure": float,
  "reason": str,
  "mode": str,
}

AI decision.json(있고 신선하면)으로 노출을 '하향'만 클램프(안전).
"""
from __future__ import annotations

import datetime as dt
import logging

from src.data.history import get_history, build_price_panel
from src.strategy.trend_swing import compute_signals, select_targets
from src.regime.regime import confirmed_regime, exposure_for_level
from src.utils import state

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def _hist_start(days: int = 500) -> str:
    return (dt.datetime.now(KST) - dt.timedelta(days=days)).strftime("%Y%m%d")


def plan_today(client, cfg: dict) -> dict:
    mode = cfg.get("strategy", {}).get("mode", "etf_trend")
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    if mode == "etf_trend":
        plan = _plan_etf_trend(client, cfg, end)
    else:
        plan = _plan_stock_momentum(client, cfg, end)
    plan = _apply_ai_decision(plan, cfg)
    logger.info("[계획] mode=%s 레짐=%d 노출=%.0f%% 목표=%s",
                plan["mode"], plan["regime_level"], plan["exposure"] * 100,
                {k: round(v, 2) for k, v in plan["targets"].items()})
    return plan


def _plan_etf_trend(client, cfg, end) -> dict:
    scfg = cfg["strategy"]
    code = scfg.get("etf_code", "069500")
    df = get_history(client, code, _hist_start(), end)
    close = df.set_index("date")["close"].astype(float)
    level = int(confirmed_regime(close, cfg).iloc[-1])
    max_exp = float(scfg.get("etf_max_exposure", 1.0))
    exposure = 0.0 if level == 0 else max_exp
    targets = {code: exposure} if exposure > 0 else {}
    reason = (f"{code} 종가 {close.iloc[-1]:,.0f}, 레짐 레벨 {level} "
              f"({'추세우호→보유' if level > 0 else '추세이탈→현금'})")
    return {"targets": targets, "regime_level": level, "exposure": exposure,
            "reason": reason, "mode": "etf_trend"}


def _plan_stock_momentum(client, cfg, end) -> dict:
    universe = [u["code"] for u in cfg["universe"]]
    proxy = cfg["strategy"].get("etf_code", "069500")
    panel = build_price_panel(client, universe, _hist_start(), end)
    if proxy not in panel:
        raise RuntimeError(f"지수 프록시 {proxy} 데이터 없음")
    close_df, elig_df, score_df = compute_signals(panel, cfg)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    reg = confirmed_regime(index_close.reindex(close_df.index).ffill(), cfg)
    last = close_df.index[-1]
    level = int(reg.loc[last])
    exposure = exposure_for_level(level, cfg)
    targets = select_targets(last, elig_df.loc[last], score_df.loc[last], exposure, cfg)
    reason = f"레짐 레벨 {level}, 적격 후보 {len(targets)}종"
    return {"targets": targets, "regime_level": level, "exposure": exposure,
            "reason": reason, "mode": "stock_momentum"}


def _apply_ai_decision(plan: dict, cfg: dict) -> dict:
    """state/decision.json 이 신선하면 노출을 '하향만' 반영(안전 클램프)."""
    dec = state.load_json("decision.json", {})
    if not dec:
        return plan
    try:
        ts = dt.datetime.fromisoformat(dec["ts"])
        age_h = (state.now_kst() - ts).total_seconds() / 3600
        max_age = float(cfg.get("ops", {}).get("decision_max_age_hours", 12))
        if age_h > max_age:
            logger.info("[AI] decision.json 만료(%.1fh) → 룰 기반 유지", age_h)
            return plan
        ai_exp = float(dec.get("max_exposure", 1.0))
        if ai_exp < plan["exposure"]:  # 하향만 허용
            scale = ai_exp / plan["exposure"] if plan["exposure"] > 0 else 0
            plan["targets"] = {k: v * scale for k, v in plan["targets"].items()}
            plan["exposure"] = ai_exp
            plan["reason"] += f" | AI 보수화 노출→{ai_exp:.0%}({dec.get('reason','')})"
            logger.info("[AI] 노출 하향 적용 → %.0f%%", ai_exp * 100)
    except Exception as e:  # noqa: BLE001
        logger.warning("[AI] decision.json 해석 실패(무시): %s", e)
    return plan
