"""AI 효과 점수판 — AI 결정이 실제로 도움이 됐는지 관측(작은 표본, 단정 아님).

decisions.jsonl(판단) + daily.jsonl(집행/성과)로 방어/공격 빈도·평균노출·
baseline 대비 변경일·방어 시점 코스피 등락을 요약한다. 향후 프롬프트 개선의 근거.
순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

from pathlib import Path

from src.engine.review import _read_daily


def compute_ai_score(decisions: list, daily: list) -> dict:
    n = len(decisions)

    def is_defensive(d: dict) -> bool:
        if str(d.get("intent")) == "defensive":
            return True
        te = d.get("target_exposure")
        return te is not None and float(te) < 1.0

    defensive = [d for d in decisions if is_defensive(d)]
    exps = [float(d["target_exposure"]) for d in decisions
            if d.get("target_exposure") is not None]
    kmoves = []
    for d in defensive:
        k = (d.get("market_state") or {}).get("kospi")
        v = k.get("change_pct") if isinstance(k, dict) else None
        if isinstance(v, (int, float)):
            kmoves.append(float(v))
    diverged = sum(1 for r in daily
                   if r.get("final_targets") is not None
                   and r.get("baseline_targets") != r.get("final_targets"))
    return {
        "checkpoints": n,
        "defensive": len(defensive),
        "offensive": n - len(defensive),
        "avg_exposure": round(sum(exps) / len(exps), 2) if exps else None,
        "diverged_days": diverged,
        "n_days": len(daily),
        "defensive_kospi_avg": round(sum(kmoves) / len(kmoves), 2) if kmoves else None,
    }


def build_ai_score(journal_dir: str = "journal") -> str:
    decisions = _read_daily(Path(journal_dir) / "decisions.jsonl")
    daily = _read_daily(Path(journal_dir) / "daily.jsonl")
    s = compute_ai_score(decisions, daily)
    lines = ["# AI 효과 점수판 (관측 — 표본 작을수록 참고용)", ""]
    lines.append(f"- AI 판단 체크포인트: {s['checkpoints']}건 "
                 f"(방어 {s['defensive']} · 공격/유지 {s['offensive']})")
    if s["avg_exposure"] is not None:
        lines.append(f"- 평균 목표노출: {s['avg_exposure']*100:.0f}%")
    lines.append(f"- baseline과 다른 목표(엔진이 AI 반영)일: {s['diverged_days']}/{s['n_days']}일")
    if s["defensive_kospi_avg"] is not None:
        tone = "선제적(시장 빠지기 전)" if s["defensive_kospi_avg"] > -0.3 else "반응적(이미 빠진 뒤)"
        lines.append(f"- 방어 결정 시점 평균 코스피: {s['defensive_kospi_avg']:+.2f}% → {tone}")
    if s["checkpoints"] == 0:
        lines.append("- (아직 AI 결정 기록 없음 — Cowork 며칠 운용 후 의미가 생깁니다)")
    lines.append("\n> 주의: 표본이 작으면 운(noise). 최소 20~30거래일 누적 후 추세로 보라.")
    return "\n".join(lines)
