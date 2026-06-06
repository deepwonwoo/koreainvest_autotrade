"""저널 리뷰 — 누적 거래/일별 스냅샷으로 성과·AI 효과 리포트.
`python main.py review` 가 호출. 실현손익은 FIFO 매칭(비용 제외 개략치).
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict, deque
from pathlib import Path


def realized_trades(trades: list[dict]) -> list[dict]:
    """trades(시간순 {code,side,qty,price})를 FIFO 매칭해 청산 손익 리스트로."""
    lots: dict[str, deque] = defaultdict(deque)
    closed = []
    for t in trades:
        code = t["code"]
        side = str(t["side"]).upper()
        qty = int(t["qty"])
        price = float(t["price"])
        if side == "BUY":
            lots[code].append([qty, price])
        elif side == "SELL":
            remaining = qty
            while remaining > 0 and lots[code]:
                lot = lots[code][0]
                take = min(remaining, lot[0])
                closed.append({"code": code, "qty": take, "buy": lot[1], "sell": price,
                               "pnl": (price - lot[1]) * take, "ret": price / lot[1] - 1})
                lot[0] -= take
                remaining -= take
                if lot[0] == 0:
                    lots[code].popleft()
    return closed


def summarize(closed: list[dict]) -> dict:
    n = len(closed)
    wins = sum(1 for c in closed if c["pnl"] > 0)
    total = sum(c["pnl"] for c in closed)
    return {"n_closed": n, "wins": wins, "win_rate": wins / n if n else 0.0,
            "total_pnl": total}


def ai_effect(daily: list[dict]) -> dict:
    """일별 baseline_targets vs final_targets 비교 → AI 개입 요약."""
    n = len(daily)
    diverged = sum(1 for r in daily
                   if r.get("baseline_targets") != r.get("final_targets")
                   and r.get("final_targets") is not None)
    exps = [r["exposure"] for r in daily if isinstance(r.get("exposure"), (int, float))]
    return {"days": n, "diverged_days": diverged,
            "avg_exposure": sum(exps) / len(exps) if exps else 0.0}


def summarize_brief(decisions: list, daily: list, days: int = 7) -> dict:
    """최근 days일 AI 결정 + 일별 평가액 요약(자가복기용)."""
    rec_dec = decisions[-days:]
    rec_day = daily[-days:]
    eqs = [d["equity"] for d in rec_day if isinstance(d.get("equity"), (int, float))]
    active = sum(1 for d in rec_dec
                 if float(d.get("target_exposure", 1.0)) < 1.0 or d.get("tilts") or d.get("vetoes"))
    return {"n_decisions": len(rec_dec), "n_days": len(rec_day), "ai_active_days": active,
            "equity_start": eqs[0] if eqs else None, "equity_end": eqs[-1] if eqs else None}


def _read_trades(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _read_daily(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def build_report(journal_dir: str = "journal") -> str:
    d = Path(journal_dir)
    trades = _read_trades(d / "trades.csv")
    daily = _read_daily(d / "daily.jsonl")
    closed = realized_trades(trades)
    s = summarize(closed)

    lines = ["# 운영 리뷰 리포트", ""]
    lines.append(f"- 총 거래 기록: {len(trades)}건 · 청산쌍: {s['n_closed']}건")
    if s["n_closed"]:
        avg = s["total_pnl"] / s["n_closed"]
        lines.append(f"- 실현손익(비용제외 개략): {s['total_pnl']:,.0f}원 · 승률 {s['win_rate']*100:.0f}% "
                     f"({s['wins']}/{s['n_closed']}) · 건당 평균 {avg:,.0f}원")
        best = max(closed, key=lambda c: c["ret"])
        worst = min(closed, key=lambda c: c["ret"])
        lines.append(f"- 최고 {best['code']} {best['ret']*100:+.1f}% · 최저 {worst['code']} {worst['ret']*100:+.1f}%")
    if daily:
        last = daily[-1]
        regs = defaultdict(int)
        ai_days = 0
        for r in daily:
            regs[r.get("regime_level")] += 1
            if "AI(" in str(r.get("reason", "")):
                ai_days += 1
        lines.append(f"- 일별 스냅샷: {len(daily)}일 · 최근 평가액 {last.get('equity',0):,.0f}원 "
                     f"(낙폭 {last.get('drawdown',0)*100:.1f}%)")
        lines.append(f"- 레짐 분포: " + ", ".join(f"L{k}:{v}" for k, v in sorted(regs.items(), key=lambda x: (x[0] is None, x[0]))))
        lines.append(f"- AI 개입 반영일: {ai_days}/{len(daily)}일")
        e = ai_effect(daily)
        lines.append(f"- AI 효과: {e['diverged_days']}/{e['days']}일 baseline과 다른 목표 · "
                     f"평균 목표노출 {e['avg_exposure']*100:.0f}%")
    if not trades and not daily:
        lines.append("- (아직 기록 없음 — dryrun/live 를 며칠 돌린 뒤 의미 있는 리뷰가 됩니다)")
    return "\n".join(lines)
