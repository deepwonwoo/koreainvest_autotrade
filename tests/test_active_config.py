# tests/test_active_config.py
from src.kis.client import load_config


def test_active_config_blocks_present():
    cfg = load_config("config")
    a = cfg["active_swing"]
    assert a["ma_fast"] == 5 and a["ma_slow"] == 20
    assert a["momentum_lookback"] == 20
    assert a["trailing_stop"] == -0.05
    active_uni = cfg["universes"]["active"]
    assert isinstance(active_uni, list) and len(active_uni) >= 10
    sleeves = {s["name"]: s for s in cfg["paper_sleeves"]}
    assert sleeves["active-daily-1m"]["capital"] == 1_000_000
    assert sleeves["active-daily-5m"]["capital"] == 5_000_000
    assert sleeves["active-daily-1m"]["strategy"] == "active_swing"
    assert sleeves["active-daily-1m"]["universe"] == "active"
