# tests/test_ailog.py
import json
from pathlib import Path
from src.engine import ailog
from src.utils import state


def test_log_decision_checkpoint_writes_judgment_with_market_state(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state.set_scope("")  # 루트(LIVE)
    state.save_json("market_snapshot.json",
                    {"kospi": {"last": 2700.0, "change_pct": -1.2}, "regime_level": 1,
                     "account": {"equity": 980000}})
    decision = {"target_exposure": 0.5, "intent": "defensive", "checkpoint": "intraday-11h",
                "tilts": {}, "vetoes": ["005930"], "reason": "코스피 약세, 방어"}
    rec = ailog.log_decision_checkpoint(decision, journal_dir=str(tmp_path / "journal"))

    assert rec["checkpoint"] == "intraday-11h" and rec["intent"] == "defensive"
    assert rec["market_state"]["kospi"]["change_pct"] == -1.2
    assert rec["market_state"]["equity"] == 980000
    lines = (tmp_path / "journal" / "decisions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    last = json.loads(lines[-1])
    assert last["scope"] == "live" and last["vetoes"] == ["005930"]
