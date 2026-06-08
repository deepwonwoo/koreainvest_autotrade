from src.broker.live import LiveBroker


class _FakeClient:
    enable_orders = True

    def get_balance_summary(self):
        # 총평가(미정산 매도대금 포함) 915,279 vs 주문가능현금 118,913
        return {"total_eval": 915_279, "cash": 118_913}

    def get_cash(self):
        return 118_913


def test_live_equity_uses_total_eval_not_orderable_cash():
    b = LiveBroker(_FakeClient())
    # 평가액은 총평가(915,279)여야 함 — 주문가능현금(118,913)으로 과소계상하면 안 됨
    assert b.equity() == 915_279
