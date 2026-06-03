"""오늘의 baseline 목표 산출 — 백테스트와 동일한 build_baseline 재사용.

반환: {
  "ranked": [code, ...],   # 점수 상위순 적격 후보(매수가능 필터 전)
  "regime_level": int,
  "exposure": float,       # baseline floor 노출(레짐별)
  "reason": str,
  "mode": "stock_momentum",
}

AI decision.json(신선하면)으로 노출을 '하향'만 클램프(안전). (Plan 3에서 틸트/veto v2 확장)
"""
from __future__ import annotations

import datetime as dt
import logging

from src.data.history import build_price_panel
from src.engine.baseline import build_baseline
from src.agent import schema

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def _hist_start(days: int = 500) -> str:
    return (dt.datetime.now(KST) - dt.timedelta(days=days)).strftime("%Y%m%d")


def plan_today(client, cfg: dict) -> dict:
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    proxy = cfg["strategy"].get("etf_code", "069500")
    universe = [u["code"] for u in cfg["universe"] if u["code"] != proxy]  # ETF는 거래 제외
    panel = build_price_panel(client, universe + [proxy], _hist_start(), end)
    if proxy not in panel:
        raise RuntimeError(f"지수 프록시 {proxy} 데이터 없음")
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in universe if c in panel}
    b = build_baseline(panel_trade, index_close, cfg)
    plan = {"ranked": b["ranked"], "regime_level": b["level"],
            "exposure": b["exposure"], "reason": b["reason"], "mode": "stock_momentum"}
    plan = _apply_ai_decision(plan, cfg)
    logger.info("[계획] 레짐=%d 노출=%.0f%% 후보=%s",
                plan["regime_level"], plan["exposure"] * 100, plan["ranked"][:5])
    return plan


def _apply_ai_decision(plan: dict, cfg: dict) -> dict:
    """state/decision.json 이 신선하면 노출을 '하향만' 반영(안전 클램프)."""
    max_age = float(cfg.get("ops", {}).get("decision_max_age_hours", 12))
    dec = schema.load_decision(max_age)
    if not dec:
        return plan
    ai_exp = dec["max_exposure"]
    if ai_exp < plan["exposure"]:  # 하향(보수화)만 허용
        plan["exposure"] = ai_exp
        plan["reason"] += f" | AI 보수화 노출→{ai_exp:.0%}({dec['reason']})"
        logger.info("[AI] 노출 하향 적용 → %.0f%% (decision %sh전)", ai_exp * 100, dec.get("age_hours"))
    else:
        logger.info("[AI] decision 노출(%.0f%%) ≥ 룰(%.0f%%) → 무시(상향 불가)",
                    ai_exp * 100, plan["exposure"] * 100)
    return plan
