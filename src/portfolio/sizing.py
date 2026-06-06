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
                   equity: float, weights: dict | None = None) -> dict[str, int]:
    """점수 상위순 최대 n종 선택(equal budget로 매수가능 판정) 후,
    weights 가 있으면 예산을 가중배분(없으면 균등). 정수주.
    종목당 예산으로 1주도 못 사면 건너뛰고 다음 순위가 승계."""
    if n <= 0 or investable <= 0:
        return {}
    eq_budget = min(investable / n, per_name_cap * equity)
    chosen: list[str] = []
    for code in ranked_codes:
        if len(chosen) >= n:
            break
        p = prices.get(code, 0)
        if p > 0 and int(eq_budget // p) >= 1:
            chosen.append(code)
    if not chosen:
        return {}
    cap_value = per_name_cap * equity
    out: dict[str, int] = {}
    wsum = sum(max(float(weights.get(c, 1.0)), 0.0) for c in chosen) or 1.0 if weights else 0
    for c in chosen:
        p = prices[c]
        if weights:
            val = min(investable * (max(float(weights.get(c, 1.0)), 0.0) / wsum), cap_value)
        else:
            val = eq_budget
        sh = int(val // p)
        if sh >= 1:
            out[c] = sh
    return out


def baseline_target_shares(ranked_codes: list[str], prices: dict[str, int],
                           exposure: float, equity: float, cfg: dict,
                           weights: dict | None = None) -> dict[str, int]:
    """레짐 노출 + 소수정예 규칙으로 종목별 목표 정수주 산출(weights=AI 틸트)."""
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    investable = exposure * equity
    n = target_position_count(investable,
                              float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    return size_positions(ranked_codes, prices, investable, n,
                          float(rcfg.get("per_name_cap", 0.35)), equity, weights)


def affordable_map(prices: dict, equity: float, cfg: dict) -> dict[str, bool]:
    """현 평가액으로 각 종목을 1주 이상 의미있게 살 수 있나(sizing과 동일 예산 기준)."""
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    n = target_position_count(equity, float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    if n <= 0 or equity <= 0:
        return {c: False for c in prices}
    budget = min(equity / n, float(rcfg.get("per_name_cap", 0.35)) * equity)
    return {c: bool(p > 0 and budget >= p) for c, p in prices.items()}


def apply_sector_cap(target_shares: dict, prices: dict, equity: float,
                     sectors: dict, max_pct: float) -> dict:
    """한 섹터 노출이 max_pct(평가액 대비) 초과면, 그 섹터 한계(최소금액) 종목부터
    제거해 상한 이내로. 종목당상한<섹터상한이라 한계 종목 제거만으로 항상 해소."""
    if equity <= 0 or max_pct <= 0 or not sectors:
        return dict(target_shares)
    out = dict(target_shares)
    cap = max_pct * equity
    while True:
        sect_val: dict[str, float] = {}
        for c, q in out.items():
            s = sectors.get(c, "_other")
            sect_val[s] = sect_val.get(s, 0.0) + prices.get(c, 0) * q
        over = [s for s, v in sect_val.items() if v > cap]
        if not over:
            return out
        s = over[0]
        members = [(c, prices.get(c, 0) * out[c]) for c in out if sectors.get(c, "_other") == s]
        members.sort(key=lambda x: x[1])      # 최소 금액(한계) 먼저
        del out[members[0][0]]
