# src/engine/ailog.py
"""AI 판단 로그 — 매 체크포인트(아침/장중)의 결정 + 그때 본 시장상태를 쌍으로 보존.

향후 알고리즘 개선·히스토리 추적의 학습 코퍼스(스펙 §6-2). 엔진의 실제 집행결과는
daily.jsonl(final_targets/skipped)에 별도로 남으므로, 여기서는 'AI가 무엇을 보고
무엇을 왜 결정했나'를 기록한다.
"""
from __future__ import annotations

from src.utils import state
from src.utils.logger import Journal


def log_decision_checkpoint(decision: dict, journal_dir: str = "journal") -> dict:
    """현재 market_snapshot.json 의 핵심을 곁들여 decisions.jsonl 에 1줄 append."""
    snap = state.load_json("market_snapshot.json", {}) or {}
    market_state = {
        "kospi": snap.get("kospi"),
        "regime_level": snap.get("regime_level"),
        "equity": (snap.get("account") or {}).get("equity"),
    }
    rec = {
        "scope": "live",
        "checkpoint": decision.get("checkpoint", ""),
        "intent": decision.get("intent", "full"),
        "target_exposure": decision.get("target_exposure"),
        "tilts": decision.get("tilts", {}) or {},
        "vetoes": decision.get("vetoes", []) or [],
        "reason": decision.get("reason", ""),
        "market_state": market_state,
    }
    Journal(journal_dir=journal_dir).archive("decisions.jsonl", rec)
    return rec
