"""AI 오버레이 — baseline(ranked+scores)에 decision(틸트/veto/노출)을 병합.
순수 함수. 룰이 하드 천장으로 노출을 클램프, AI는 직접 주문하지 않는다.
"""
from __future__ import annotations


def apply_overlay(ranked: list, scores: dict, floor: float, ceiling: float,
                  decision: dict | None) -> dict:
    """반환 {ranked, weights{code:rel}, exposure, note}."""
    if not decision:
        return {"ranked": list(ranked), "weights": {c: 1.0 for c in ranked},
                "exposure": floor, "note": ""}
    vetoes = set(decision.get("vetoes", []))
    tilts = decision.get("tilts", {})
    r = [c for c in ranked if c not in vetoes]
    eff = {c: float(scores.get(c, 0.0)) * float(tilts.get(c, 1.0)) for c in r}
    r.sort(key=lambda c: eff[c], reverse=True)
    weights = {c: float(tilts.get(c, 1.0)) for c in r}
    ai_exp = float(decision.get("target_exposure", floor))
    exposure = min(max(ai_exp, 0.0), ceiling)     # 양방향, 하드 천장 불가침
    return {"ranked": r, "weights": weights, "exposure": exposure,
            "note": str(decision.get("reason", ""))}
