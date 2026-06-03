from src.agent.schema import validate


def test_v2_clamps_tilts_and_exposure():
    d = validate({"target_exposure": 1.5, "tilts": {"005930": 2.0, "000270": 0.1},
                  "vetoes": ["035720"], "regime_level": 5})
    assert d["target_exposure"] == 1.0           # [0,1] 클램프
    assert d["tilts"]["005930"] == 1.5           # [0.5,1.5] 클램프
    assert d["tilts"]["000270"] == 0.5
    assert d["vetoes"] == ["035720"]
    assert d["regime_level"] == 3


def test_backward_compat_max_exposure():
    d = validate({"max_exposure": 0.4})
    assert d["target_exposure"] == 0.4           # 구 필드 매핑
    assert d["tilts"] == {} and d["vetoes"] == []
