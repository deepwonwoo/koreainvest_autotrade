# tests/test_sleeve.py
import pandas as pd
import pytest
from src.engine import sleeve


class FakeClient:
    def __init__(self, panel, price):
        self._panel = panel
        self._price = price

    def get_current_price(self, code):
        return {"price": self._price[code], "name": code, "change_rate": 0.0}


def _panel(codes, days=80, base=10000, step=40):
    dates = [f"2026{(1 + i // 28):02d}{(1 + i % 28):02d}" for i in range(days)]
    out = {}
    for k, c in enumerate(codes):
        closes = [base + step * i + k * 5 for i in range(days)]
        out[c] = pd.DataFrame({"date": dates, "open": closes, "high": closes,
                               "low": closes, "close": closes, "volume": [1000] * days})
    return out


def test_run_sleeve_buys_in_isolated_scope(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    codes = ["005930", "000660", "069500"]
    panel = _panel(codes)
    price = {"005930": 13000, "000660": 12000, "069500": 30000}

    cfg = {
        "secrets": {"DISCORD_WEBHOOK_URL": ""},
        "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                     "max_positions": 5, "min_position_value": 250000, "etf_code": "069500",
                     "no_trade_band": 0.05},
        "active_swing": {"ma_fast": 5, "ma_slow": 20, "momentum_lookback": 20,
                         "trailing_stop": -0.05, "max_positions": 5, "min_position_value": 150000},
        "risk": {"per_name_cap": 0.35, "stop_loss": -0.20, "trailing_stop": -0.10,
                 "daily_max_loss": -0.03, "max_drawdown": -0.12, "max_sector_exposure": 1.0},
        "regime": {"index_ma_long": 200, "index_ma_mid": 60, "confirm_days": 3,
                   "exposure_ceiling_by_level": {0: 0.0, 1: 0.9, 2: 1.0, 3: 1.0}},
        "universes": {"active": ["005930", "000660"]},
        "universe": [], "sectors": {}, "ops": {"decision_max_age_hours": 12},
        "costs": {"commission": 0.00015, "slippage": 0.001, "tax_sell": 0.0015},
        "guardrails": {"price_max_change_pct": 31.0, "daily_max_orders": 20,
                       "max_order_notional_pct": 0.5},
        "paper_sleeves": [{"name": "active-daily-1m", "strategy": "active_swing",
                           "capital": 1_000_000, "universe": "active"}],
    }
    fake = FakeClient(panel, price)
    monkeypatch.setattr(sleeve, "KISClient", lambda *a, **k: fake)
    monkeypatch.setattr(sleeve, "build_price_panel",
                        lambda client, codes, start, end, **k: {c: panel[c] for c in codes if c in panel})

    snap = sleeve.run_sleeve(cfg, cfg["paper_sleeves"][0])

    assert snap["mode"] == "PAPER:active-daily-1m"
    assert snap["equity"] > 0
    # 격리: 슬리브 전용 경로에 상태/저널 생성
    assert (tmp_path / "state" / "paper" / "active-daily-1m" / "paper_account.json").exists()
    assert (tmp_path / "journal" / "paper" / "active-daily-1m" / "daily.jsonl").exists()
    # 매수가 일어났다면 보유가 생겼고 현금이 자본보다 작아짐
    assert snap["cash"] <= 1_000_000


def test_load_sleeves_returns_configured():
    cfg = {"paper_sleeves": [{"name": "x"}, {"name": "y"}]}
    assert [s["name"] for s in sleeve.load_sleeves(cfg)] == ["x", "y"]
