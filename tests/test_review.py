from src.engine.review import realized_trades, summarize, ai_effect


def test_realized_fifo():
    trades = [
        {"code": "A", "side": "BUY", "qty": 10, "price": 100},
        {"code": "A", "side": "BUY", "qty": 10, "price": 110},
        {"code": "A", "side": "SELL", "qty": 15, "price": 120},
    ]
    closed = realized_trades(trades)
    # 15주 매도: 10@100→+200, 5@110→+50
    assert len(closed) == 2
    assert closed[0]["pnl"] == 200 and closed[1]["pnl"] == 50


def test_summarize_win_rate():
    closed = [{"pnl": 200}, {"pnl": 50}, {"pnl": -30}]
    s = summarize(closed)
    assert s["n_closed"] == 3
    assert s["wins"] == 2
    assert abs(s["win_rate"] - 2 / 3) < 1e-9
    assert s["total_pnl"] == 220


def test_ai_effect_counts_divergence():
    daily = [
        {"exposure": 0.6, "baseline_targets": {"A": 2}, "final_targets": {"A": 1}},
        {"exposure": 1.0, "baseline_targets": {"A": 1}, "final_targets": {"A": 1}},
    ]
    e = ai_effect(daily)
    assert e["days"] == 2
    assert e["diverged_days"] == 1            # 첫날만 baseline≠final
    assert abs(e["avg_exposure"] - 0.8) < 1e-9
