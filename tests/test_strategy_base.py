# tests/test_strategy_base.py
import pandas as pd
import pytest
from src.strategy.base import Strategy, StrategyContext, register, get_strategy


def test_context_holds_inputs_and_meta_defaults_empty():
    ctx = StrategyContext(panel={}, index_close=pd.Series(dtype=float), prices={},
                          holdings_qty={}, equity=1_000_000.0, cfg={}, decision=None,
                          today="2026-06-18")
    assert ctx.equity == 1_000_000.0
    assert ctx.meta == {}          # side-channel for diagnostics, starts empty


def test_registry_roundtrip_and_unknown_raises():
    class Dummy(Strategy):
        name = "dummy_x"
        def universe(self, cfg): return ["005930"]
        def propose_targets(self, ctx): return {"005930": 1}
    register(Dummy())
    s = get_strategy("dummy_x")
    assert s.universe({}) == ["005930"]
    assert s.effective_cfg({"a": 1}) == {"a": 1}   # base default = passthrough
    with pytest.raises(KeyError):
        get_strategy("nope_strategy")
