# tests/test_cli_1b.py
import json
from pathlib import Path
import main
from src.utils import state


def test_decide_logs_checkpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state.set_scope("")
    state.save_json("market_snapshot.json", {"kospi": {"change_pct": -2.0}, "regime_level": 1,
                                             "account": {"equity": 1_000_000}})

    class Args:
        exposure = 0.5; level = 1; reason = "방어"; tilts = None; vetoes = "005930"
        news = None; intent = "defensive"; checkpoint = "intraday-13h"
    main.cmd_decide(Args())

    lines = Path("journal/decisions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(lines[-1])
    assert rec["checkpoint"] == "intraday-13h" and rec["intent"] == "defensive"
    assert rec["market_state"]["kospi"]["change_pct"] == -2.0


def test_daily_report_cmd_writes_and_prints(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("journal").mkdir()
    main.cmd_daily_report({"paper_sleeves": []})
    out = capsys.readouterr().out
    assert "일일 리포트" in out
    assert (Path("journal/reports")).exists()
