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


def test_daily_report_includes_account_check_and_aiscore(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("state").mkdir()
    Path("state/positions.json").write_text(json.dumps({
        "equity": 2_000_000, "cash": 500000, "day_ret": -0.01, "drawdown": -0.03,
        "regime_level": 2, "exposure": 0.8,
        "holdings": {"005930": {"name": "삼성전자", "qty": 5, "pnl_rate": 0.07}}}),
        encoding="utf-8")
    _write_jsonl(Path("journal/decisions.jsonl"),
                 [{"ts": "2026-06-18T09:00:00", "intent": "full", "target_exposure": 1.0}])
    text = daily_report.build_daily_report({"paper_sleeves": []}, today="2026-06-18")
    assert "계좌 1분 점검" in text
    assert "삼성전자" in text and "2,000,000" in text
    assert "AI 효과(누적)" in text


def test_daily_report_bench_section(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_jsonl(Path("journal/daily.jsonl"),
                 [{"ts": "2026-06-01T09:00:00", "equity": 1_000_000},
                  {"ts": "2026-06-05T09:00:00", "equity": 990_000}])
    import src.engine.daily_report as dr
    monkeypatch.setattr(dr, "relative_perf", lambda journal_dir, code: {
        "days": 2, "system_ret": -0.01, "bench_ret": -0.03, "excess": 0.02,
        "span": ("2026-06-01", "2026-06-05")})
    text = dr.build_daily_report({"paper_sleeves": []}, today="2026-06-05")
    assert "벤치마크 대비" in text and "초과 +2.0%p" in text and "우위" in text


def test_write_daily_report_saves_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("journal").mkdir()
    cfg = {"paper_sleeves": []}
    text, path = daily_report.write_daily_report(cfg, today="2026-06-18")
    assert path == Path("journal/reports/2026-06-18.md")
    assert path.exists() and path.read_text(encoding="utf-8") == text
