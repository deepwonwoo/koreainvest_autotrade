# tests/test_cli_paper_run.py
import main


def test_cmd_paper_run_all_iterates_sleeves(monkeypatch):
    calls = []
    cfg = {"paper_sleeves": [{"name": "a", "strategy": "active_swing"},
                             {"name": "b", "strategy": "active_swing"}]}

    import src.engine.sleeve as sleeve
    monkeypatch.setattr(sleeve, "run_sleeve", lambda c, s: calls.append(s["name"]) or {"equity": 1.0})
    main.cmd_paper_run(cfg, sleeve_name=None, run_all=True)
    assert calls == ["a", "b"]


def test_cmd_paper_run_single_sleeve(monkeypatch):
    calls = []
    cfg = {"paper_sleeves": [{"name": "a", "strategy": "active_swing"},
                             {"name": "b", "strategy": "active_swing"}]}
    import src.engine.sleeve as sleeve
    monkeypatch.setattr(sleeve, "run_sleeve", lambda c, s: calls.append(s["name"]) or {"equity": 1.0})
    main.cmd_paper_run(cfg, sleeve_name="b", run_all=False)
    assert calls == ["b"]
