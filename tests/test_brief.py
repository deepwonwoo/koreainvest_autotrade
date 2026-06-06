from src.engine.review import summarize_brief


def test_summarize_brief():
    decisions = [{"target_exposure": 1.0, "tilts": {}, "vetoes": []},
                 {"target_exposure": 0.6, "tilts": {"A": 1.3}, "vetoes": ["B"]}]
    daily = [{"equity": 1_000_000}, {"equity": 980_000}]
    s = summarize_brief(decisions, daily, days=7)
    assert s["n_decisions"] == 2
    assert s["ai_active_days"] == 1          # 두번째만 노출↓/틸트/veto
    assert s["equity_start"] == 1_000_000 and s["equity_end"] == 980_000
