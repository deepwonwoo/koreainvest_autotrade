# tests/test_compare.py
import json
from pathlib import Path
from src.engine import compare


def test_series_metrics_basic():
    series = [("2026-06-01", 1000.0), ("2026-06-02", 1100.0),
              ("2026-06-03", 990.0), ("2026-06-04", 1045.0)]
    m = compare.series_metrics(series)
    assert round(m["cum_return"], 4) == round(1045.0 / 1000.0 - 1, 4)
    assert m["mdd"] < 0                      # 1100→990 낙폭 존재
    assert m["days"] == 4
    assert isinstance(m["sharpe"], float)


def test_series_metrics_handles_short_series():
    assert compare.series_metrics([])["cum_return"] == 0.0
    assert compare.series_metrics([("2026-06-01", 1000.0)])["days"] == 1


def test_relative_perf_excess(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "journal").mkdir()
    with open(tmp_path / "journal" / "daily.jsonl", "w", encoding="utf-8") as f:
        for ts, eq in [("2026-06-01T09:00:00", 1_000_000), ("2026-06-05T09:00:00", 1_020_000)]:
            f.write(json.dumps({"ts": ts, "equity": eq}) + "\n")
    monkeypatch.setattr(compare, "benchmark_cum", lambda s, e, code="069500": 0.01)
    rp = compare.relative_perf()
    assert round(rp["system_ret"], 4) == 0.02
    assert rp["bench_ret"] == 0.01
    assert round(rp["excess"], 4) == 0.01
    assert rp["days"] == 2


def test_build_compare_includes_live_and_sleeves(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # 실돈(루트) 저널
    (tmp_path / "journal").mkdir()
    with open(tmp_path / "journal" / "daily.jsonl", "w", encoding="utf-8") as f:
        for ts, eq in [("2026-06-01T09:00:00", 1_000_000), ("2026-06-02T09:00:00", 1_010_000)]:
            f.write(json.dumps({"ts": ts, "equity": eq}) + "\n")
    # 슬리브 저널
    sdir = tmp_path / "journal" / "paper" / "active-daily-1m"
    sdir.mkdir(parents=True)
    with open(sdir / "daily.jsonl", "w", encoding="utf-8") as f:
        for ts, eq in [("2026-06-01T09:00:00", 1_000_000), ("2026-06-02T09:00:00", 1_025_000)]:
            f.write(json.dumps({"ts": ts, "equity": eq}) + "\n")

    cfg = {"paper_sleeves": [{"name": "active-daily-1m"}],
           "backtest": {"benchmark": "069500"}}
    monkeypatch.setattr(compare, "benchmark_cum", lambda start, end, code="069500": 0.012)
    text = compare.build_compare(cfg)
    assert "실돈(LIVE)" in text
    assert "active-daily-1m" in text
    assert "KODEX200" in text
