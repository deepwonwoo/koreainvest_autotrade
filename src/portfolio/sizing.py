"""소수정예 포지션 사이징 — 정수주 + 매수가능 필터 + 자본별 N 자동조정.
순수 함수(외부 의존 없음) → 단위테스트 용이.
"""
from __future__ import annotations


def target_position_count(investable: float, min_position_value: float,
                          max_positions: int) -> int:
    """투자가능액으로 동시 보유할 목표 종목수. 자본↑ → N↑(천장 max_positions)."""
    if investable <= 0:
        return 0
    n = int(investable // min_position_value)
    return max(1, min(n, max_positions))


def size_positions(ranked_codes: list[str], prices: dict[str, int],
                   investable: float, n: int, per_name_cap: float,
                   equity: float) -> dict[str, int]:
    """점수 상위순(ranked_codes)으로 최대 n종을 정수주 배정.
    종목당 예산으로 1주도 못 사면 건너뛰고 다음 순위가 승계."""
    if n <= 0 or investable <= 0:
        return {}
    budget = min(investable / n, per_name_cap * equity)
    out: dict[str, int] = {}
    for code in ranked_codes:
        if len(out) >= n:
            break
        p = prices.get(code, 0)
        if p <= 0:
            continue
        shares = int(budget // p)
        if shares < 1:
            continue
        out[code] = shares
    return out


def baseline_target_shares(ranked_codes: list[str], prices: dict[str, int],
                           exposure: float, equity: float, cfg: dict) -> dict[str, int]:
    """레짐 노출 + 소수정예 규칙으로 종목별 목표 정수주 산출."""
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    investable = exposure * equity
    n = target_position_count(investable,
                              float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    return size_positions(ranked_codes, prices, investable, n,
                          float(rcfg.get("per_name_cap", 0.35)), equity)
