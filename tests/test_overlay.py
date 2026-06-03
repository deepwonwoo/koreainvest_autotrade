from src.engine.overlay import apply_overlay


def test_no_decision_uses_floor():
    ov = apply_overlay(["B", "A"], {"A": 0.1, "B": 0.2}, floor=0.7, ceiling=0.9, decision=None)
    assert ov["exposure"] == 0.7
    assert ov["ranked"] == ["B", "A"]
    assert ov["weights"] == {"B": 1.0, "A": 1.0}


def test_veto_and_tilt_reorder():
    dec = {"target_exposure": 1.0, "tilts": {"A": 1.5}, "vetoes": ["C"]}
    ov = apply_overlay(["B", "A", "C"], {"A": 0.10, "B": 0.12, "C": 0.30},
                       floor=0.7, ceiling=0.9, decision=dec)
    assert "C" not in ov["ranked"]                 # veto
    assert ov["ranked"] == ["A", "B"]              # A tilt 1.5*0.10=0.15 > B 0.12
    assert ov["exposure"] == 0.9                   # 1.0 → ceiling 클램프


def test_ai_can_lower_exposure():
    dec = {"target_exposure": 0.3}
    ov = apply_overlay(["A"], {"A": 0.1}, floor=0.7, ceiling=0.9, decision=dec)
    assert ov["exposure"] == 0.3                   # 하향 허용
