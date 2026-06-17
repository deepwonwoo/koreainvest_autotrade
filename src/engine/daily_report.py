# src/engine/daily_report.py
"""일일 리포트(결정론적 바닥) — 그날의 사실을 컴파일(스펙 §6-3).

Cowork 없이도 항상 생성된다. Cowork 마감 작업(scripts/cowork_report.md)이 이 파일을
읽어 서술형으로 확장한다. 순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

import csv
from pathlib import Path

from src.engine.review import _read_daily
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


def build_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal") -> str:
    today = today or state.today_str()
    j = Path(journal_dir)
    lines = [f"# 일일 리포트 — {today}", ""]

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

    lines.append("\n> 이 리포트는 결정론적으로 생성됨. Cowork 마감 작업이 서술형 분석으로 확장.")
    return "\n".join(lines)


def write_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal") -> tuple[str, Path]:
    today = today or state.today_str()
    text = build_daily_report(cfg, today=today, journal_dir=journal_dir)
    path = Path(journal_dir) / "reports" / f"{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text, path
