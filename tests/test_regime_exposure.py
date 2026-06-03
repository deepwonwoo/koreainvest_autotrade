from src.regime.regime import exposure_floor_for_level, exposure_ceiling_for_level


def test_floor_and_ceiling(cfg):
    assert exposure_floor_for_level(0, cfg) == 0.0
    assert exposure_floor_for_level(1, cfg) == 0.35
    assert exposure_ceiling_for_level(1, cfg) == 0.55
    assert exposure_ceiling_for_level(3, cfg) == 1.0
