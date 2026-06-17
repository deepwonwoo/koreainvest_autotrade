# tests/test_daily_report.py
import json
from pathlib import Path
from src.engine import daily_report


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_build_daily_report_compiles_facts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_jsonl(Path("journal/daily.jsonl"),
                 [{"ts": "2026-06-18T09:05:00", "equity": 1_010_000, "regime_level": 1,
                   "exposure": 0.7, "drawdown": -0.01}])
    _write_jsonl(Path("journal/paper/active-daily-1m/daily.jsonl"),
                 [{"ts": "2026-06-18T09:10:00", "equity": 1_025_000}])
    _write_jsonl(Path("journal/decisions.jsonl"),
                 [{"ts": "2026-06-18T11:00:00", "checkpoint": "intraday-11h",
                   "intent": "defensive", "target_exposure": 0.6, "reason": "코스피 약세"}])
    Path("journal/trades.csv").write_text(
        "ts,mode,code,name,side,qty,price,reason\n"
        "2026-06-18 09:06,LIVE,005930,삼성전자,BUY,2,70000,리밸런스\n", encoding="utf-8")

    cfg = {"paper_sleeves": [{"name": "active-daily-1m"}]}
    text = daily_report.build_daily_report(cfg, today="2026-06-18")
    assert "2026-06-18" in text
    assert "1,010,000" in text                 # 실돈 평가액
    assert "active-daily-1m" in text
    assert "intraday-11h" in text              # AI 판단 타임라인
    assert "삼성전자" in text                   # 오늘 체결


def test_write_daily_report_saves_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("journal").mkdir()
    cfg = {"paper_sleeves": []}
    text, path = daily_report.write_daily_report(cfg, today="2026-06-18")
    assert path == Path("journal/reports/2026-06-18.md")
    assert path.exists() and path.read_text(encoding="utf-8") == text
