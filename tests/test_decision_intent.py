# tests/test_decision_intent.py
from src.agent import schema


def test_validate_defaults_intent_full_and_keeps_checkpoint():
    d = schema.validate({"target_exposure": 0.8})
    assert d["intent"] == "full"
    assert d["checkpoint"] == ""


def test_validate_clamps_unknown_intent_to_full():
    d = schema.validate({"target_exposure": 0.5, "intent": "yolo"})
    assert d["intent"] == "full"


def test_validate_accepts_defensive_and_checkpoint():
    d = schema.validate({"target_exposure": 0.3, "intent": "defensive",
                         "checkpoint": "intraday-11h"})
    assert d["intent"] == "defensive"
    assert d["checkpoint"] == "intraday-11h"


def test_write_decision_persists_intent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = schema.write_decision(target_exposure=0.4, intent="defensive", checkpoint="intraday-13h")
    again = schema.load_decision(max_age_hours=24)
    assert again["intent"] == "defensive" and again["checkpoint"] == "intraday-13h"
