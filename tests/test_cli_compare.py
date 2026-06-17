# tests/test_cli_compare.py
import main


def test_cmd_compare_prints_report(monkeypatch, capsys):
    import src.engine.compare as compare
    monkeypatch.setattr(compare, "build_compare", lambda cfg: "REPORT-BODY-XYZ")
    main.cmd_compare({"paper_sleeves": []})
    assert "REPORT-BODY-XYZ" in capsys.readouterr().out
