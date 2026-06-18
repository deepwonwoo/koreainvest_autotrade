"""
AI decision.json 스키마 — 검증·클램프·읽기/쓰기.

AI(Cowork)는 시장을 보고 '오늘 위험도/노출'만 기록한다. 이 모듈이 값을
안전 범위로 강제(클램프)하므로, AI가 무슨 값을 써도 시스템은 안전하다.
실제 '위험 낮추기만 반영'은 planner 가 담당(노출 하향만 수용).
"""
from __future__ import annotations

import datetime as dt
import logging

from src.utils import state

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))

DECISION_FILE = "decision.json"


def validate(d: dict) -> dict:
    """필드를 안전 범위로 클램프한 정규화 dict 반환(v2: 노출·틸트·veto)."""
    tilts = {}
    for k, v in (d.get("tilts") or {}).items():
        try:
            tilts[str(k)] = max(0.5, min(1.5, float(v)))
        except (TypeError, ValueError):
            continue
    vetoes = [str(c) for c in (d.get("vetoes") or [])]
    tgt = d.get("target_exposure", d.get("max_exposure", 1.0))  # 구 필드 호환
    intent = str(d.get("intent", "full"))
    if intent not in ("defensive", "full"):
        intent = "full"
    return {
        "ts": d.get("ts") or dt.datetime.now(KST).isoformat(),
        "regime_level": max(0, min(3, int(d.get("regime_level", 1)))),
        "target_exposure": max(0.0, min(1.0, float(tgt))),
        "tilts": tilts,
        "vetoes": vetoes,
        "reason": str(d.get("reason", ""))[:300],
        "news_summary": str(d.get("news_summary", ""))[:500],
        "source": str(d.get("source", "cowork")),
        "intent": intent,
        "checkpoint": str(d.get("checkpoint", "")),
    }


def write_decision(*, target_exposure: float, regime_level: int = 1,
                   tilts: dict | None = None, vetoes: list | None = None,
                   reason: str = "", news_summary: str = "", source: str = "cowork",
                   intent: str = "full", checkpoint: str = "") -> dict:
    d = validate({"target_exposure": target_exposure, "regime_level": regime_level,
                  "tilts": tilts or {}, "vetoes": vetoes or [],
                  "reason": reason, "news_summary": news_summary, "source": source,
                  "intent": intent, "checkpoint": checkpoint})
    state.save_json(DECISION_FILE, d)
    logger.info("[decision] 저장: 노출 %.0f%% 레짐 %d tilt%d veto%d (%s/%s/%s)",
                d["target_exposure"] * 100, d["regime_level"], len(d["tilts"]),
                len(d["vetoes"]), d["source"], d["intent"], d["checkpoint"] or "-")
    return d


def load_decision(max_age_hours: float = 12.0) -> dict | None:
    """신선하고 유효하면 정규화 dict, 아니면 None(룰 폴백)."""
    raw = state.load_json(DECISION_FILE, {})
    if not raw:
        return None
    try:
        d = validate(raw)
        age_h = (dt.datetime.now(KST) - dt.datetime.fromisoformat(d["ts"])).total_seconds() / 3600
        if age_h > max_age_hours:
            logger.info("[decision] 만료(%.1fh > %.0fh) → 룰 폴백", age_h, max_age_hours)
            return None
        d["age_hours"] = round(age_h, 1)
        return d
    except Exception as e:  # noqa: BLE001
        logger.warning("[decision] 해석 실패 → 룰 폴백: %s", e)
        return None
