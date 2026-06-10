"""_guarded_execute 회귀 — 매도 대금이 같은 패스의 매수를 조달해야 한다."""
from src.engine import trader


class _FakeBroker:
    is_live = False

    def __init__(self, cash):
        self.cash = cash
        self.log = []

    def get_cash(self):
        return self.cash

    def sell(self, code, qty, price, order_type=None):
        self.cash += qty * price
        self.log.append(("SELL", code, qty))
        return True

    def buy(self, code, qty, price, order_type=None):
        self.cash -= qty * price
        self.log.append(("BUY", code, qty))
        return True


class _FakeJournal:
    def trade(self, *a, **k):
        pass


def test_sell_funds_buy_same_pass(monkeypatch):
    monkeypatch.setattr(trader.guards, "halt_active", lambda *a, **k: False)
    broker = _FakeBroker(cash=0)                      # 현금 0 — 매도해야만 매수 가능
    quotes = {"A": {"price": 100, "change_rate": 0}, "B": {"price": 100, "change_rate": 0}}
    orders = [("BUY", "B", 10), ("SELL", "A", 10)]   # 정렬로 매도 먼저 처리됨
    trades, skipped = trader._guarded_execute(broker, {"guardrails": {}}, orders, quotes,
                                              equity=2000, label="PAPER", journal=_FakeJournal(),
                                              name_map={}, reason_default="r", force_sell={}, buy_cost=0.0)
    assert trades[0][:3] == ("SELL", "A", 10)         # 매도 먼저
    assert any(t[:3] == ("BUY", "B", 10) for t in trades)  # 매도대금으로 매수 성사(버그면 0주)
    assert skipped == []


def test_halt_blocks_all(monkeypatch):
    monkeypatch.setattr(trader.guards, "halt_active", lambda *a, **k: True)
    broker = _FakeBroker(cash=10000)
    quotes = {"B": {"price": 100, "change_rate": 0}}
    trades, skipped = trader._guarded_execute(broker, {"guardrails": {}}, [("BUY", "B", 10)], quotes,
                                              equity=10000, label="PAPER", journal=_FakeJournal(),
                                              name_map={}, reason_default="r", force_sell={}, buy_cost=0.0)
    assert trades == []                               # HALT → 전면 차단
    assert skipped[0]["why"] == "HALT"                # 차단 사유도 학습데이터로 남김
