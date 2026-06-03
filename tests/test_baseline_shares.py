from src.portfolio.sizing import baseline_target_shares


def test_baseline_shares_uses_floor_and_affordability(cfg):
    ranked = ["005930", "034220"]
    prices = {"005930": 360_500, "034220": 16_690}
    # equity 1,000,000, exposure 0.35 → investable 350,000; N=1; budget=min(350000, 0.35*1e6)=350000
    got = baseline_target_shares(ranked, prices, exposure=0.35,
                                 equity=1_000_000, cfg=cfg)
    assert got == {"034220": 350_000 // 16_690}   # 비싼주 제외, 싼주 1슬롯


def test_zero_exposure_empty(cfg):
    assert baseline_target_shares(["005930"], {"005930": 100}, 0.0, 1_000_000, cfg) == {}
