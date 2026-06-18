# src/engine/daily_report.py
"""일일 리포트(결정론적 바닥) — 그날의 사실을 컴파일(스펙 §6-3).

Cowork 없이도 항상 생성된다. Cowork 마감 작업(scripts/cowork_report.md)이 이 파일을
읽어 서술형으로 확장한다. 순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from src.engine.review import _read_daily
from src.engine.ai_score import compute_ai_score
from src.engine.compare import relative_perf
from src.utils import state


def _last_equity(daily_path: Path, today: str) -> dict | None:
    rows = _read_daily(daily_path)
    todays = [r for r in rows if str(r.get("ts", "")).startswith(today)]
    if todays:
        return todays[-1]
    return rows[-1] if rows else None


def _today_rows_csv(path: Path, today: str) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if str(r.get("ts", "")).startswith(today)]


def _today_decisions(path: Path, today: str) -> list[dict]:
    return [r for r in _read_daily(path) if str(r.get("ts", "")).startswith(today)]


def _account_check(state_dir: str) -> list[str]:
    """state/positions.json 으로 '1분 점검' 섹션(계좌·보유 손익). 디스코드 푸시용."""
    pp = Path(state_dir) / "positions.json"
    if not pp.exists():
        return []
    try:
        pos = json.loads(pp.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not pos:
        return []
    out = ["## 계좌 1분 점검",
           f"- 평가액 {pos.get('equity', 0):,.0f}원 · 현금 {pos.get('cash', 0):,.0f}원 "
           f"· 당일 {float(pos.get('day_ret', 0))*100:+.2f}% "
           f"· 낙폭 {float(pos.get('drawdown', 0))*100:.1f}%",
           f"- 레짐 L{pos.get('regime_level', '-')} · "
           f"목표노출 {float(pos.get('exposure', 0))*100:.0f}%"]
    hold = pos.get("holdings") or {}
    if hold:
        for c, h in hold.items():
            out.append(f"  · {h.get('name', c)} {h.get('qty')}주 "
                       f"{float(h.get('pnl_rate', 0))*100:+.1f}%")
    else:
        out.append("  · 보유 없음(현금)")
    out.append("")
    return out


def build_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal", state_dir: str = "state") -> str:
    today = today or state.today_str()
    j = Path(journal_dir)
    lines = [f"# 일일 리포트 — {today}", ""]
    lines += _account_check(state_dir)   # 1분 점검(계좌·보유) — 사용자가 직접 안 돌려도 됨

    live = _last_equity(j / "daily.jsonl", today)
    if live:
        lines.append("## 실돈(LIVE)")
        lines.append(f"- 평가액 {live.get('equity', 0):,.0f}원 · 레짐 L{live.get('regime_level', '-')} "
                     f"· 목표노출 {float(live.get('exposure', 0))*100:.0f}% "
                     f"· 낙폭 {float(live.get('drawdown', 0))*100:.1f}%")
    else:
        lines.append("## 실돈(LIVE)\n- (오늘 스냅샷 없음)")

    lines.append("\n## 모의 슬리브")
    for sl in cfg.get("paper_sleeves", []):
        row = _last_equity(j / "paper" / sl["name"] / "daily.jsonl", today)
        if row:
            lines.append(f"- {sl['name']}: 평가액 {row.get('equity', 0):,.0f}원")
        else:
            lines.append(f"- {sl['name']}: (기록 없음)")

    trades = _today_rows_csv(j / "trades.csv", today)
    lines.append(f"\n## 오늘 체결 ({len(trades)}건)")
    for t in trades:
        lines.append(f"- [{t.get('mode')}] {t.get('side')} {t.get('name')}({t.get('code')}) "
                     f"{t.get('qty')}주 @{int(float(t.get('price', 0))):,} — {t.get('reason', '')}")
    if not trades:
        lines.append("- 체결 없음")

    decs = _today_decisions(j / "decisions.jsonl", today)
    lines.append(f"\n## AI 판단 타임라인 ({len(decs)}건)")
    for d in decs:
        ck = d.get("checkpoint") or "morning"
        lines.append(f"- {str(d.get('ts',''))[11:16]} [{ck}/{d.get('intent','full')}] "
                     f"노출 {d.get('target_exposure')} — {(d.get('reason') or '')[:80]}")
    if not decs:
        lines.append("- AI 결정 없음(룰 폴백)")

    rp = relative_perf(journal_dir, cfg.get("backtest", {}).get("benchmark", "069500"))
    if rp["bench_ret"] is not None:
        verdict = "우위 ✅" if (rp["excess"] or 0) >= 0 else "열위 ⚠️"
        lines.append(f"\n## 벤치마크 대비 (운영 {rp['days']}일)")
        lines.append(f"- 시스템 {rp['system_ret']*100:+.1f}% vs KODEX200 {rp['bench_ret']*100:+.1f}% "
                     f"→ 초과 {rp['excess']*100:+.1f}%p ({verdict})")
        lines.append("  (짧은 기간 절대수익은 노이즈 — '벤치 대비'로 빨리 판단하라)")

    sc = compute_ai_score(_read_daily(j / "decisions.jsonl"), _read_daily(j / "daily.jsonl"))
    lines.append(f"\n## AI 효과(누적)")
    lines.append(f"- 체크포인트 {sc['checkpoints']} (방어 {sc['defensive']}) · "
                 f"평균노출 {(sc['avg_exposure'] or 0)*100:.0f}% · "
                 f"baseline변경 {sc['diverged_days']}/{sc['n_days']}일")

    lines.append("\n> 결정론적 생성. Cowork 마감 작업이 서술형 분석으로 확장.")
    return "\n".join(lines)


def write_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal", state_dir: str = "state") -> tuple[str, Path]:
    today = today or state.today_str()
    text = build_daily_report(cfg, today=today, journal_dir=journal_dir, state_dir=state_dir)
    path = Path(journal_dir) / "reports" / f"{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text, path
