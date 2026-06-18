from src.engine.ai_score import compute_ai_score, build_ai_score


def test_compute_ai_score_counts():
    decisions = [
        {"intent": "full", "target_exposure": 1.0,
         "market_state": {"kospi": {"change_pct": 0.5}}},
        {"intent": "defensive", "target_exposure": 0.5,
         "market_state": {"kospi": {"change_pct": -2.0}}},
        {"intent": "full", "target_exposure": 0.8,           # <1.0 → 노출기준 방어로 카운트
         "market_state": {"kospi": {"change_pct": -1.0}}},
    ]
    daily = [{"baseline_targets": {"A": 1}, "final_targets": {"A": 1}},
             {"baseline_targets": {"A": 2}, "final_targets": {"A": 1}}]
    s = compute_ai_score(decisions, daily)
    assert s["checkpoints"] == 3
    assert s["defensive"] == 2 and s["offensive"] == 1
    assert s["avg_exposure"] == round((1.0 + 0.5 + 0.8) / 3, 2)
    assert s["diverged_days"] == 1
    assert s["defensive_kospi_avg"] == round((-2.0 + -1.0) / 2, 2)


def test_build_ai_score_empty(tmp_path):
    txt = build_ai_score(journal_dir=str(tmp_path))
    assert "AI 효과" in txt and "아직 AI 결정 기록 없음" in txt


def test_cmd_ai_score_prints(monkeypatch, capsys):
    import main
    import src.engine.ai_score as a
    monkeypatch.setattr(a, "build_ai_score", lambda journal_dir="journal": "AISCORE-XYZ")
    main.cmd_ai_score({})
    assert "AISCORE-XYZ" in capsys.readouterr().out
