"""외국인·기관 수급 — AI 오버레이 입력(best-effort).
KIS 투자자 매매동향 조회 → 최근 N일 순매수 정규화. 실패 시 {} 반환(매매는 계속).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _to_int(v):
    try:
        return int(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return 0


def summarize_flows(rows: list[dict], days: int = 5) -> dict:
    """rows: KIS 일자별 투자자(최근일 우선). 최근 days일 외국인·기관 순매수 합·추세."""
    recent = rows[:days]
    f = sum(_to_int(r.get("frgn_ntby_qty")) for r in recent)
    o = sum(_to_int(r.get("orgn_ntby_qty")) for r in recent)
    return {"foreign_net": f, "inst_net": o,
            "foreign_trend": "buy" if f > 0 else ("sell" if f < 0 else "flat")}


def get_flows(client, code: str, days: int = 5) -> dict:
    """KIS에서 종목 투자자 매매동향 조회 → summarize. 실패 시 {}."""
    try:
        rows = client.get_investor_trend(code)
        return summarize_flows(rows, days)
    except Exception as e:  # noqa: BLE001
        logger.debug("[flows] %s 수급 조회 실패(생략): %s", code, e)
        return {}
